"""Authentication: mobile/email + 4-digit PIN, Google sign-in (Emergent-managed), activation & reset codes.
Sessions stay valid until the user signs out (logout bumps session_version, which revokes every token)."""
import os
import re
import secrets
from datetime import timedelta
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


@auth_router.post("/auth/register")
async def register(body: RegisterIn, request: Request):
    rate_limit(request, "register", 10)
    _check_pins(body.pin, body.confirm_pin)
    mobile = normalize_mobile(body.mobile)
    email = normalize_email(body.email)
    google = read_token(body.google_token, "google") if body.google_token else None
    if google:
        email = google["email"]
    if await db.users.find_one({"mobile": mobile}) or (email and await db.users.find_one({"email": email})):
        raise HTTPException(409, "ACCOUNT_EXISTS")
    user = {"id": uid(), "name": body.name.strip(), "mobile": mobile, "email": email, "pin_hash": hash_pin(body.pin),
            "role": "customer", "status": "active", "source": "google" if google else "app", "google_linked": bool(google),
            "email_verified": bool(google), "notif_prefs": {}, "session_version": 0, "created_at": now_iso()}
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(409, "ACCOUNT_EXISTS")
    await notify(user["id"], "account", "Welcome to Tez", f"Hi {user['name'].split()[0]}, your TezHelp account is ready.", "/", push=False)
    await audit(user, "register", "user", user["id"], {"google": bool(google)})
    return session_response(user)


class GoogleIn(BaseModel):
    session_id: str = Field(min_length=6, max_length=512)


@auth_router.post("/auth/google")
async def google_auth(body: GoogleIn, request: Request):
    """Exchanges the one-time Emergent session_id. Known email -> signed in; new email -> profile step."""
    rate_limit(request, "google", 30)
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
        if user["status"] == "inactive":
            raise HTTPException(403, "This account is inactive. Please contact TezHelp support.")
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
    if user["status"] == "inactive":
        raise HTTPException(403, "This account is inactive. Please contact TezHelp support.")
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
