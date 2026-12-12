"""Authentication: mobile/email + 4-digit PIN, Google sign-in (our own, or Emergent-managed until you switch), activation & reset codes.
Sessions stay valid until the user signs out (logout bumps session_version, which revokes every token)."""
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

auth_router = APIRouter(prefix="/api")
SESSION_MINUTES = 60 * 24 * 365 * 10  # effectively permanent; revoked only by logout / PIN reset / deactivation
CODE_DAYS = 7


def public_user(u: dict) -> dict:
    return {k: u.get(k) for k in ("id", "name", "mobile", "email", "role", "status", "notif_prefs", "created_at", "google_linked")} | {"has_pin": bool(u.get("pin_hash")) or bool(u.get("has_pin"))}


def session_response(user: dict) -> dict:
    token = make_token({"purpose": "session", "sub": user["id"], "sv": user.get("session_version", 0)}, SESSION_MINUTES)
    return {"token": token, "user": public_user(user)}


def normalize_email(raw: str | None) -> str | None:
    e = (raw or "").strip().lower()
    if not e:
        return None
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e):
        raise HTTPException(400, "Enter a valid email address")
    return e


async def find_by_identifier(identifier: str) -> dict | None:
    ident = (identifier or "").strip()
    if "@" in ident:
        return await db.users.find_one({"email": normalize_email(ident)})
    return await db.users.find_one({"mobile": normalize_mobile(ident)})


def _check_pins(pin: str, confirm: str):
    validate_pin(pin)
    if pin != confirm:
        raise HTTPException(400, "PINs do not match")


async def issue_access_code(user_id: str) -> str:
    """6-digit one-time code an admin shares with the customer to activate the account or reset the PIN."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    await db.users.update_one({"id": user_id}, {"$set": {
        "access_code_hash": hash_pin(code), "access_code_attempts": 0,
        "access_code_expires": (now() + timedelta(days=CODE_DAYS)).isoformat()}})
    return code


class LoginIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=120)
    pin: str


@auth_router.post("/auth/login")
async def login(body: LoginIn, request: Request):
    rate_limit(request, "login", 60)  # generous: many users share carrier NAT IPs
    validate_pin(body.pin)
    user = await find_by_identifier(body.identifier)
    rate_limit(request, f"login:{(user or {}).get('id') or body.identifier.strip().lower()}", 20, 900)
    if user and user["status"] == "pending_activation":
        raise HTTPException(403, "ACTIVATION_REQUIRED")
    if user and user["status"] == "banned":
        raise HTTPException(403, "This account has been suspended. Please contact TezHelp support.")
    if user and user["status"] == "inactive":
        raise HTTPException(403, "This account is inactive. Please contact TezHelp support.")
    if user and pin_failures(request, user["id"]) >= 5:
        raise HTTPException(429, "Too many wrong PIN attempts. Try again in 15 minutes or reset your PIN.")
    if not user or not check_pin(body.pin, user.get("pin_hash")):
        if user:
            pin_failures(request, user["id"], record=True)
        raise HTTPException(401, "Mobile/email or PIN is incorrect")
    await db.users.update_one({"id": user["id"]}, {"$set": {"failed_pin_attempts": 0, "last_login_at": now_iso()}})
    return session_response(user)


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mobile: str
    email: Optional[str] = None
    pin: str
    confirm_pin: str
    google_token: Optional[str] = None
    accept_terms: bool = False


@auth_router.post("/auth/register")
async def register(body: RegisterIn, request: Request):
    rate_limit(request, "register", 10)
    need_agreement(body.accept_terms)
    _check_pins(body.pin, body.confirm_pin)
    mobile = normalize_mobile(body.mobile)
    email = normalize_email(body.email)
    google = read_token(body.google_token, "google") if body.google_token else None
    if google:
        email = google["email"]
    if await db.users.find_one({"mobile": mobile}) or (email and await db.users.find_one({"email": email})):
        raise HTTPException(409, "ACCOUNT_EXISTS")
    try:
        from ld_policies import legal_version
    except ModuleNotFoundError:
        from backend.ld_policies import legal_version
    user = {"id": uid(), "name": body.name.strip(), "mobile": mobile, "email": email, "pin_hash": hash_pin(body.pin),
            "role": "customer", "status": "active", "source": "google" if google else "app", "google_linked": bool(google),
            "email_verified": bool(google), "notif_prefs": {}, "session_version": 0, "created_at": now_iso(), "terms_accepted_at": now_iso(), "terms_version": await legal_version()}
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(409, "ACCOUNT_EXISTS")
    await notify(user["id"], "account", "Welcome to Tez", f"Hi {user['name'].split()[0]}, your TezHelp account is ready.", "/", push=False)
    await audit(user, "register", "user", user["id"], {"google": bool(google)})
    return session_response(user)


class GoogleIn(BaseModel):
    session_id: str = Field(min_length=6, max_length=512)


# ------------------------------------------------------------------ Google sign-in without Emergent
# The app sends the person to /auth/google/start, Google sends them back to /auth/google/callback, and the callback hands the app
# a one-time `session_id` on its own redirect address. The app then posts that to /auth/google exactly as it does today.
# Turned on by GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET + GOOGLE_REDIRECT_URI (https://<your api>/api/auth/google/callback).
# GOOGLE_ALLOWED_REDIRECTS is a comma list of prefixes the app may be sent back to, e.g. "https://app.tezhelp.com/,tez://".
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_SESSION_MINUTES = 5


def google_configured() -> bool:
    return all(os.environ.get(k) for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI"))


def _allowed_redirect(url: str) -> bool:
    prefixes = [p.strip() for p in (os.environ.get("GOOGLE_ALLOWED_REDIRECTS") or "tez://").split(",") if p.strip()]
    return any(url.startswith(p) for p in prefixes) and "\n" not in url and "\r" not in url


def _with_param(url: str, key: str, value: str) -> str:
    frag = ""
    if "#" in url:
        url, frag = url.split("#", 1)
        frag = "#" + frag
    return f"{url}{'&' if '?' in url else '?'}{key}={value}{frag}"


async def _google_verify_id_token(id_token: str) -> dict:
    """Checks Google's signature, audience and expiry. Blocking network fetch of Google's keys, so run in a thread."""
    def check():
        from google.auth.transport import requests as g_requests
        from google.oauth2 import id_token as g_id
        return g_id.verify_oauth2_token(id_token, g_requests.Request(), os.environ["GOOGLE_CLIENT_ID"])
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(check)


@auth_router.get("/auth/google/start")
async def google_start(redirect: str, request: Request):
    from fastapi.responses import RedirectResponse
    rate_limit(request, "google_start", 60)
    if not google_configured():
        raise HTTPException(404, "Google sign-in is not set up on this server")
    if not _allowed_redirect(redirect):
        raise HTTPException(400, "That return address is not allowed")
    state = make_token({"purpose": "google_state", "redirect": redirect, "n": secrets.token_urlsafe(8)}, 10)
    q = httpx.QueryParams({"client_id": os.environ["GOOGLE_CLIENT_ID"], "redirect_uri": os.environ["GOOGLE_REDIRECT_URI"], "response_type": "code",
                           "scope": "openid email profile", "state": state, "prompt": "select_account"})
    return RedirectResponse(f"{GOOGLE_AUTH_URL}?{q}", status_code=302)


@auth_router.get("/auth/google/callback")
async def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    from fastapi.responses import RedirectResponse
    rate_limit(request, "google_cb", 60)
    try:
        st = read_token(state, "google_state")
    except HTTPException:
        raise HTTPException(400, "This sign-in link expired. Please try again.")
    back = st["redirect"]
    if not _allowed_redirect(back):
        raise HTTPException(400, "That return address is not allowed")
    if error or not code:
        return RedirectResponse(_with_param(back, "google_error", "cancelled"), status_code=302)
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post(GOOGLE_TOKEN_URL, data={"code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"], "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                                                 "redirect_uri": os.environ["GOOGLE_REDIRECT_URI"], "grant_type": "authorization_code"})
    if r.status_code != 200 or not r.json().get("id_token"):
        return RedirectResponse(_with_param(back, "google_error", "failed"), status_code=302)
    try:
        claims = await _google_verify_id_token(r.json()["id_token"])
    except Exception:  # noqa: BLE001
        return RedirectResponse(_with_param(back, "google_error", "failed"), status_code=302)
    if not claims.get("email") or not claims.get("email_verified"):
        return RedirectResponse(_with_param(back, "google_error", "unverified"), status_code=302)
    sid = secrets.token_urlsafe(32)
    await db.google_sessions.insert_one({"id": sid, "email": claims["email"], "name": claims.get("name", ""), "used": False,
                                         "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=GOOGLE_SESSION_MINUTES)).isoformat()})
    return RedirectResponse(_with_param(back, "session_id", sid), status_code=302)


async def _claim_google_session(sid: str) -> Optional[dict]:
    """One use only. Returns None if it isn't one of ours, or was already used, or expired."""
    now = datetime.now(timezone.utc).isoformat()
    row = await db.google_sessions.find_one_and_update({"id": sid, "used": False, "expires_at": {"$gt": now}}, {"$set": {"used": True, "used_at": now}})
    return {"email": row["email"], "name": row.get("name", "")} if row else None


@auth_router.post("/auth/google")
async def google_auth(body: GoogleIn, request: Request):
    """Exchanges the one-time session_id from our own Google flow (or, until you switch, Emergent's). Known email -> signed in; new email -> profile step."""
    rate_limit(request, "google", 30)
    data = await _claim_google_session(body.session_id)
    if data is None and await db.google_sessions.find_one({"id": body.session_id}):
        raise HTTPException(401, "Google sign-in expired. Please try again.")      # ours, but already used or out of time
    if data is None:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get("https://api.emergent.sh/auth/v1/env/oauth/session-data", headers={"X-Session-ID": body.session_id})
        if r.status_code != 200:
            raise HTTPException(401, "Google sign-in expired. Please try again.")
        data = r.json()
    email = normalize_email(data.get("email"))
    if not email:
        raise HTTPException(401, "Google did not share an email address")
    user = await db.users.find_one({"email": email})
    if user:
        if user["status"] in ("inactive", "banned"):
            raise HTTPException(403, "This account is not active. Please contact TezHelp support.")
        upd = {"google_linked": True, "email_verified": True, "last_login_at": now_iso()}
        if user["status"] == "pending_activation":
            # Google proves ownership of the email the admin registered; account becomes active, PIN set later.
            upd.update({"status": "active", "activated_at": now_iso()})
        await db.users.update_one({"id": user["id"]}, {"$set": upd})
        user = await db.users.find_one({"id": user["id"]})
        return {"status": "signed_in", **session_response(user), "needs_pin": not user.get("pin_hash")}
    token = make_token({"purpose": "google", "email": email, "name": data.get("name", "")}, 30)
    return {"status": "needs_profile", "google_token": token, "email": email, "name": data.get("name", "")}


class SetPinIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=120)
    code: str = Field(min_length=6, max_length=6)
    pin: str
    confirm_pin: str


@auth_router.post("/auth/set-pin")
async def set_pin(body: SetPinIn, request: Request):
    """Activate an admin-created account or reset a PIN with the 6-digit code from TezHelp."""
    rate_limit(request, "set_pin", 10)
    _check_pins(body.pin, body.confirm_pin)
    user = await find_by_identifier(body.identifier)
    bad = HTTPException(400, "That code is not valid. Ask TezHelp support for a new one.")
    if not user or not user.get("access_code_hash") or user.get("access_code_expires", "") < now_iso() \
            or user.get("access_code_attempts", 0) >= 5:
        raise bad
    if user["status"] in ("inactive", "banned"):
        raise HTTPException(403, "This account is not active. Please contact TezHelp support.")
    if not check_pin(body.code, user["access_code_hash"]):
        await db.users.update_one({"id": user["id"]}, {"$inc": {"access_code_attempts": 1}})
        raise bad
    activating = user["status"] == "pending_activation"
    await db.users.update_one({"id": user["id"]}, {
        "$set": {"pin_hash": hash_pin(body.pin), "status": "active", "failed_pin_attempts": 0, "locked_until": "",
                 **({"activated_at": now_iso()} if activating else {})},
        "$inc": {"session_version": 1}, "$unset": {"access_code_hash": "", "access_code_expires": "", "access_code_attempts": ""}})
    user = await db.users.find_one({"id": user["id"]})
    if activating:
        await notify(user["id"], "account", "Account activated", "Your TezHelp account is active. Welcome to Tez.", "/", push=False)
    await audit(user, "activate" if activating else "reset_pin", "user", user["id"])
    return session_response(user)


class ChangePinIn(BaseModel):
    current_pin: Optional[str] = None
    pin: str
    confirm_pin: str


@auth_router.post("/auth/change-pin")
async def change_pin(body: ChangePinIn, request: Request, user: dict = Depends(current_user)):
    rate_limit(request, f"change_pin:{user['id']}", 10, 900)
    _check_pins(body.pin, body.confirm_pin)
    full = await db.users.find_one({"id": user["id"]})
    if full.get("pin_hash") and not check_pin(body.current_pin or "", full["pin_hash"]):
        raise HTTPException(400, "Current PIN is incorrect")
    await db.users.update_one({"id": user["id"]}, {"$set": {"pin_hash": hash_pin(body.pin)}})
    await audit(user, "change_pin", "user", user["id"])
    return {"ok": True}


@auth_router.post("/auth/logout")
async def logout(user: dict = Depends(current_user)):
    await db.users.update_one({"id": user["id"]}, {"$inc": {"session_version": 1}})
    return {"ok": True}
