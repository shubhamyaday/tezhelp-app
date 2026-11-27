import asyncio
import hashlib
import hmac
import json
import os
import urllib.parse
from contextlib import suppress
from datetime import date, timedelta
from typing import List, Optional

import requests
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.errors import DuplicateKeyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware

try:
    from backend.core import *  # noqa
    from backend.clerk_auth import clerk_router, verify_session_token
    from backend.push import register_device
    from backend.admin import admin_router, run_reminders
except ModuleNotFoundError:
    from core import *  # noqa
    from clerk_auth import clerk_router, verify_session_token
    from push import register_device
    from admin import admin_router, run_reminders

INDEXES: dict[str, list[IndexModel]] = {
    "users": [IndexModel([("id", ASCENDING)], unique=True, name="id"),
              IndexModel([("mobile", ASCENDING)], unique=True, name="mobile")],
    "households": [IndexModel([("id", ASCENDING)], unique=True, name="id"), IndexModel([("user_id", ASCENDING)], name="user")],
    "services": [IndexModel([("id", ASCENDING)], unique=True, name="id")],
    "addons": [IndexModel([("id", ASCENDING)], unique=True, name="id")],
    "plans": [IndexModel([("id", ASCENDING)], unique=True, name="id")],
    "memberships": [IndexModel([("id", ASCENDING)], unique=True, name="id"), IndexModel([("user_id", ASCENDING)], name="user"),
                    IndexModel([("activation_order_id", ASCENDING)], unique=True, sparse=True, name="activation_order")],
    "bookings": [IndexModel([("id", ASCENDING)], unique=True, name="id"), IndexModel([("user_id", ASCENDING)], name="user"),
                 IndexModel([("date", ASCENDING), ("slot", ASCENDING)], name="date_slot"),
                 IndexModel([("idempotency_key", ASCENDING)], unique=True, sparse=True, name="idem")],
    "orders": [IndexModel([("id", ASCENDING)], unique=True, name="id"),
               IndexModel([("idempotency_key", ASCENDING)], unique=True, name="idem"),
               IndexModel([("razorpay_order_id", ASCENDING)], unique=True, sparse=True, name="rzp_order")],
    "notifications": [IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_time"),
                      IndexModel([("dedupe", ASCENDING)], sparse=True, name="dedupe")],
    "tez_messages": [IndexModel([("user_id", ASCENDING), ("created_at", ASCENDING)], name="user_time")],
    "webhook_events": [IndexModel([("event_id", ASCENDING)], unique=True, name="event")],
}


async def ensure_indexes() -> None:
    for collection, models in INDEXES.items():
        for model in models:
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:
                logger.error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)


app = FastAPI(title="Tez API")


@app.get("/health", include_in_schema=False)
@app.head("/health", include_in_schema=False)
async def health():
    return {"status": "ok"}


api = APIRouter(prefix="/api")


def public_user(u: dict) -> dict:
    return {k: u.get(k) for k in ("id", "name", "mobile", "email", "role", "status", "notif_prefs", "created_at")}


# ================================================================== AUTH
class PhoneVerifiedIn(BaseModel):
    clerk_token: str


class LoginIn(BaseModel):
    mobile: str
    pin: str


class RegisterIn(BaseModel):
    verification_token: str
    name: str = Field(min_length=2, max_length=80)
    email: Optional[str] = None
    pin: str
    confirm_pin: str


class SetPinIn(BaseModel):
    verification_token: str
    pin: str
    confirm_pin: str


def _clerk_verified_phone(clerk_user_id: str) -> str:
    sk = os.environ.get("CLERK_SECRET_KEY", "")
    r = requests.get(f"https://api.clerk.com/v1/users/{clerk_user_id}", timeout=15,
                     headers={"Authorization": f"Bearer {sk}", "User-Agent": "tez-backend"})
    if r.status_code != 200:
        raise HTTPException(401, "Could not confirm your mobile number. Please try again.")
    for p in r.json().get("phone_numbers", []):
        if (p.get("verification") or {}).get("status") == "verified":
            return p["phone_number"]
    raise HTTPException(401, "Mobile number is not verified")


@api.post("/auth/phone-verified")
async def phone_verified(body: PhoneVerifiedIn, request: Request):
    rate_limit(request, "phone_verified", 20)
    claims = verify_session_token(body.clerk_token)
    phone = await run_in_threadpool(_clerk_verified_phone, claims["sub"])
    mobile = normalize_mobile(phone)
    user = await db.users.find_one({"mobile": mobile})
    status = "none" if not user else ("pending_activation" if user["status"] == "pending_activation" else
                                      "inactive" if user["status"] == "inactive" else "active")
    token = make_token({"purpose": "phone", "mobile": mobile}, 15)
    return {"verification_token": token, "mobile": mobile, "account_status": status,
            "name": (user or {}).get("name") if user else None}


def session_response(user: dict) -> dict:
    token = make_token({"purpose": "session", "sub": user["id"], "sv": user.get("session_version", 0)}, 60 * 24 * 30)
    return {"token": token, "user": public_user(user)}


@api.post("/auth/login")
async def login(body: LoginIn, request: Request):
    rate_limit(request, "login", 30)
    mobile = normalize_mobile(body.mobile)
    rate_limit(request, f"login:{mobile}", 10, 900, per_ip=False)
    validate_pin(body.pin)
    user = await db.users.find_one({"mobile": mobile})
    if user and user["status"] == "pending_activation":
        raise HTTPException(403, "ACTIVATION_REQUIRED")
    if user and user["status"] == "inactive":
        raise HTTPException(403, "This account is inactive. Please contact TezHelp support.")
    if user and user.get("locked_until", "") > now_iso():
        raise HTTPException(429, "Too many wrong PIN attempts. Reset your PIN or try again in 15 minutes.")
    if not user or not check_pin(body.pin, user.get("pin_hash")):
        if user:
            fails = user.get("failed_pin_attempts", 0) + 1
            upd = {"failed_pin_attempts": fails}
            if fails >= 5:
                upd = {"failed_pin_attempts": 0, "locked_until": (now() + timedelta(minutes=15)).isoformat()}
            await db.users.update_one({"id": user["id"]}, {"$set": upd})
        raise HTTPException(401, "Mobile number or PIN is incorrect")
    await db.users.update_one({"id": user["id"]}, {"$set": {"failed_pin_attempts": 0, "last_login_at": now_iso()}})
    return session_response(user)


def _check_pins(pin: str, confirm: str):
    validate_pin(pin)
    if pin != confirm:
        raise HTTPException(400, "PINs do not match")


@api.post("/auth/register")
async def register(body: RegisterIn, request: Request):
    rate_limit(request, "register", 10)
    v = read_token(body.verification_token, "phone")
    _check_pins(body.pin, body.confirm_pin)
    if await db.users.find_one({"mobile": v["mobile"]}):
        raise HTTPException(409, "ACCOUNT_EXISTS")
    user = {"id": uid(), "name": body.name.strip(), "mobile": v["mobile"], "email": (body.email or "").strip() or None,
            "pin_hash": hash_pin(body.pin), "role": "customer", "status": "active", "source": "app",
            "mobile_verified": True, "notif_prefs": {}, "session_version": 0, "created_at": now_iso()}
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(409, "ACCOUNT_EXISTS")
    await notify(user["id"], "account", "Welcome to Tez", f"Hi {user['name'].split()[0]}, your TezHelp account is ready.", "/", push=False)
    await audit(user, "register", "user", user["id"])
    return session_response(user)


@api.post("/auth/set-pin")
async def set_pin(body: SetPinIn, request: Request):
    """Account activation (admin-created customers) and PIN reset. Requires verified mobile."""
    rate_limit(request, "set_pin", 10)
    v = read_token(body.verification_token, "phone")
    _check_pins(body.pin, body.confirm_pin)
    user = await db.users.find_one({"mobile": v["mobile"]})
    if not user:
        raise HTTPException(404, "NO_ACCOUNT")
    if user["status"] == "inactive":
        raise HTTPException(403, "This account is inactive. Please contact TezHelp support.")
    activating = user["status"] == "pending_activation"
    sv = user.get("session_version", 0) + 1
    await db.users.update_one({"id": user["id"]}, {"$set": {
        "pin_hash": hash_pin(body.pin), "status": "active", "mobile_verified": True, "session_version": sv,
        "failed_pin_attempts": 0, "locked_until": "", **({"activated_at": now_iso()} if activating else {})}})
    user = await db.users.find_one({"id": user["id"]})
    if activating:
        await notify(user["id"], "account", "Account activated", "Your TezHelp account is active. Welcome to Tez.", "/", push=False)
    await audit(user, "activate" if activating else "reset_pin", "user", user["id"])
    return session_response(user)


@api.post("/auth/logout")
async def logout(user: dict = Depends(current_user)):
    await db.users.update_one({"id": user["id"]}, {"$inc": {"session_version": 1}})
    return {"ok": True}


@api.get("/me")
async def me(user: dict = Depends(current_user)):
    m = await active_membership(user["id"])
    return {"user": public_user(user), "membership": await membership_view(m) if m else None,
            "unread": await db.notifications.count_documents({"user_id": user["id"], "read": False})}


class ProfileIn(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    notif_prefs: Optional[dict] = None


@api.patch("/me")
async def update_me(body: ProfileIn, user: dict = Depends(current_user)):
    upd = {k: v for k, v in body.model_dump().items() if v is not None}
    if "name" in upd and len(upd["name"].strip()) < 2:
        raise HTTPException(400, "Enter your full name")
    if upd:
        await db.users.update_one({"id": user["id"]}, {"$set": upd})
    return public_user(clean(await db.users.find_one({"id": user["id"]})))


class PushIn(BaseModel):
    platform: str
    device_token: str


@api.post("/register-push", status_code=201)
async def register_push(body: PushIn, user: dict = Depends(current_user)):
    await register_device(user["id"], body.platform, body.device_token)
    return {"status": "registered"}


# ================================================================== CATALOG (public)
def public_service(s: dict) -> dict:
    return {k: s.get(k) for k in ("id", "name", "description", "category", "price", "gst_rate", "duration_mins",
                                  "image_url", "includes", "instructions", "one_time_enabled", "unit_label", "sort")}


@api.get("/catalog/services")
async def catalog_services():
    items = await db.services.find({"active": True}, {"_id": 0}).sort("sort", 1).to_list(100)
    return [public_service(s) for s in items]


@api.get("/catalog/services/{sid}")
async def catalog_service(sid: str, user: dict | None = Depends(optional_user)):
    s = await db.services.find_one({"id": sid, "active": True}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Service not available")
    m = await active_membership(user["id"]) if user else None
    addons = await eligible_addons(s, m)
    return {**public_service(s), "addons": addons}


async def eligible_addons(service: dict, membership: dict | None) -> list[dict]:
    out = []
    async for a in db.addons.find({"active": True, "service_ids": service["id"]}, {"_id": 0}).sort("sort", 1):
        if a.get("member_only") and not membership:
            continue
        if a.get("plan_ids") and (not membership or membership["plan_id"] not in a["plan_ids"]):
            if a.get("member_only"):
                continue
        out.append({k: a.get(k) for k in ("id", "name", "description", "price", "gst_rate", "duration_mins", "max_qty", "member_only")})
    return out


@api.get("/catalog/plans")
async def catalog_plans():
    plans = await db.plans.find({"active": True}, {"_id": 0}).sort("sort", 1).to_list(50)
    svc = {s["id"]: s["name"] async for s in db.services.find({}, {"id": 1, "name": 1})}
    for p in plans:
        p["included_services"] = [{"id": i, "name": svc.get(i, "Service")} for i in p.get("included_service_ids", [])]
        p["gst_amount"] = r2(p["price"] * p.get("gst_rate", 0) / 100)
        p["total"] = r2(p["price"] + p["gst_amount"])
    return plans


@api.get("/catalog/availability/{sid}")
async def catalog_availability(sid: str):
    s = await db.services.find_one({"id": sid, "active": True}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Service not available")
    return await availability(s)


@api.get("/app-config")
async def app_config():
    s = await get_settings()
    kid, _ = razorpay_keys()
    return {k: s[k] for k in ("support_phone", "support_email", "whatsapp_number", "terms_text", "privacy_text",
                              "concierge_name", "concierge_hours", "cancel_cutoff_hours")} | {"payments_enabled": bool(kid)}


# ================================================================== HOUSEHOLDS
class HouseholdIn(BaseModel):
    name: str = Field(default="Home", max_length=60)
    flat: str = Field(min_length=1, max_length=60)
    society: str = Field(min_length=2, max_length=120)
    address: str = Field(default="", max_length=240)
    locality: str = Field(min_length=2, max_length=120)
    city: str = Field(default="Gurugram", max_length=60)
    pincode: str = Field(default="", max_length=10)
    access_instructions: str = Field(default="", max_length=400)
    bathrooms: int = Field(default=1, ge=1, le=10)
    preferences: str = Field(default="", max_length=400)


@api.get("/households")
async def list_households(user: dict = Depends(current_user)):
    return await db.households.find({"user_id": user["id"], "archived": {"$ne": True}}, {"_id": 0}).to_list(50)


@api.post("/households")
async def create_household(body: HouseholdIn, user: dict = Depends(current_user)):
    if await db.households.count_documents({"user_id": user["id"], "archived": {"$ne": True}}) >= 10:
        raise HTTPException(400, "You can save up to 10 households")
    h = {"id": uid(), "user_id": user["id"], **body.model_dump(), "created_at": now_iso()}
    await db.households.insert_one(h)
    return clean(h)


@api.put("/households/{hid}")
async def update_household(hid: str, body: HouseholdIn, user: dict = Depends(current_user)):
    h = await db.households.find_one({"id": hid, "user_id": user["id"]})
    if not h:
        raise HTTPException(404, "Household not found")
    data = body.model_dump()
    # address changes on a household with an active membership go to admin approval
    locked = await db.memberships.find_one({"household_id": hid, "status": {"$in": ["active", "paused"]}})
    restricted = {k: data[k] for k in ("flat", "society", "address", "locality", "city", "pincode") if data[k] != h.get(k)}
    if locked and restricted:
        for k in restricted:
            data.pop(k)
        await db.households.update_one({"id": hid}, {"$set": {**data, "pending_change": {**restricted, "requested_at": now_iso()}}})
        await audit(user, "household_change_requested", "household", hid, restricted)
        return {**clean(await db.households.find_one({"id": hid})), "approval_required": True}
    await db.households.update_one({"id": hid}, {"$set": data})
    return clean(await db.households.find_one({"id": hid}))


@api.delete("/households/{hid}")
async def delete_household(hid: str, user: dict = Depends(current_user)):
    await expire_stale_pending()
    if await db.bookings.find_one({"household_id": hid, "status": {"$in": ["confirmed", "pending_payment"]}}) or \
            await db.memberships.find_one({"household_id": hid, "status": {"$in": ["active", "paused"]}}):
        raise HTTPException(400, "This household has an active membership or upcoming booking")
    await db.households.update_one({"id": hid, "user_id": user["id"]}, {"$set": {"archived": True}})
    return {"ok": True}


# ================================================================== BOOKINGS
class AddonSel(BaseModel):
    id: str
    qty: int = Field(default=1, ge=1, le=20)


class QuoteIn(BaseModel):
    service_id: str
    household_id: str
    addons: List[AddonSel] = []
    use_membership: bool = True
    date: Optional[str] = None
    slot: Optional[str] = None


class BookingIn(QuoteIn):
    date: str
    slot: str
    idempotency_key: str = Field(min_length=8, max_length=128)
    notes: str = Field(default="", max_length=400)


async def build_quote(user: dict, body: QuoteIn) -> dict:
    service = await db.services.find_one({"id": body.service_id, "active": True}, {"_id": 0})
    if not service:
        raise HTTPException(404, "Service not available")
    household = await db.households.find_one({"id": body.household_id, "user_id": user["id"], "archived": {"$ne": True}}, {"_id": 0})
    if not household:
        raise HTTPException(404, "Household not found")
    m = await active_membership(user["id"])
    covered, note, mv = False, "", None
    if m and body.use_membership:
        mv = await membership_view(m)
        plan = m.get("plan_snapshot", {})
        if service["id"] not in plan.get("included_service_ids", []):
            note = "This service is not included in your membership."
        elif m["status"] != "active":
            note = "Your membership is paused."
        elif mv["visits_remaining"] <= 0:
            note = "You have used all visits for this period."
        elif body.date and body.date > m["end_date"]:
            note = f"Your membership is valid until {m['end_date']}. Pick an earlier date to use a covered visit."
        elif plan.get("household_bound", True) and m.get("household_id") and m["household_id"] != household["id"]:
            note = "Your membership covers a different household."
        else:
            covered = True
            note = "Covered by your membership."
    if not covered and not service.get("one_time_enabled", True):
        raise HTTPException(400, note or "This service is available to members only.")
    lines = [line(service["name"], service["price"], 1, service.get("gst_rate", 0), "service", covered, service["id"])]
    eligible = {a["id"]: a for a in await eligible_addons(service, m)}
    for sel in body.addons:
        a = eligible.get(sel.id)
        if not a:
            raise HTTPException(400, "One of the selected add-ons is not available")
        if sel.qty > int(a.get("max_qty") or 1):
            raise HTTPException(400, f"Maximum quantity for {a['name']} is {a.get('max_qty') or 1}")
        lines.append(line(a["name"], a["price"], sel.qty, a.get("gst_rate", 0), "addon", False, a["id"]))
    q = totals(lines)
    return {**q, "service": public_service(service), "household": household, "covered": covered,
            "membership_note": note, "membership_id": m["id"] if covered else None,
            "visits_remaining": mv["visits_remaining"] if mv else None,
            "duration_mins": int(service.get("duration_mins") or 0)}


@api.post("/bookings/quote")
async def quote(body: QuoteIn, user: dict = Depends(current_user)):
    return await build_quote(user, body)


async def create_order(user: dict, kind: str, ref_id: str, amount: float, idem: str, description: str) -> dict:
    """Server-side Razorpay order; idempotent on idem key."""
    kid, _ = razorpay_keys()
    existing = await db.orders.find_one({"idempotency_key": idem}, {"_id": 0})
    if existing and existing.get("razorpay_order_id"):
        return existing
    rz = razorpay_client()
    paise = int(round(amount * 100))
    order = {"id": uid(), "idempotency_key": idem, "user_id": user["id"], "kind": kind, "ref_id": ref_id,
             "amount": amount, "amount_paise": paise, "currency": "INR", "status": "CREATING", "description": description,
             "created_at": now_iso()}
    try:
        await db.orders.insert_one(order)
    except DuplicateKeyError:
        raise HTTPException(409, "Payment is already being prepared. Please retry in a moment.")
    try:
        r = await run_in_threadpool(rz.order.create, {"amount": paise, "currency": "INR", "payment_capture": 1,
                                                      "receipt": "tz_" + hashlib.sha256(idem.encode()).hexdigest()[:30],
                                                      "notes": {"kind": kind, "ref_id": ref_id, "user_id": user["id"]}})
    except Exception as e:
        logger.error(f"razorpay order failed: {e}")
        await db.orders.update_one({"id": order["id"]}, {"$set": {"status": "CREATE_FAILED"}})
        raise HTTPException(502, "Could not start the payment. Please try again.")
    await db.orders.update_one({"id": order["id"]}, {"$set": {"razorpay_order_id": r["id"], "status": "CREATED"}})
    order["razorpay_order_id"] = r["id"]
    order["status"] = "CREATED"
    order.pop("_id", None)
    return order


def checkout_payload(order: dict, user: dict) -> dict:
    kid, _ = razorpay_keys()
    return {"key_id": kid, "order_id": order["razorpay_order_id"], "amount": order["amount_paise"], "currency": "INR",
            "description": order["description"], "prefill": {"name": user.get("name"), "contact": user.get("mobile"),
                                                              "email": user.get("email") or ""}}


def booking_code() -> str:
    return "TZ" + uid().replace("-", "")[:6].upper()


@api.post("/bookings")
async def create_booking(body: BookingIn, user: dict = Depends(current_user)):
    existing = await db.bookings.find_one({"idempotency_key": body.idempotency_key, "user_id": user["id"]}, {"_id": 0})
    if existing:
        return await booking_with_payment(existing, user)
    q = await build_quote(user, body)
    if not await slot_is_free(await db.services.find_one({"id": body.service_id}, {"_id": 0}), body.date, body.slot):
        raise HTTPException(409, "That slot was just taken. Please pick another time.")
    paid_needed = q["total"] > 0
    if paid_needed:
        razorpay_client()  # fail before holding a slot when payments are not configured
    b = {"id": uid(), "code": booking_code(), "user_id": user["id"], "customer_name": user["name"], "customer_mobile": user["mobile"],
         "household_id": q["household"]["id"], "household_snapshot": q["household"], "service_id": body.service_id,
         "service_name": q["service"]["name"], "type": "membership" if q["covered"] else "one_time",
         "membership_id": q["membership_id"], "covered": q["covered"], "date": body.date, "slot": body.slot,
         "duration_mins": q["duration_mins"], "lines": q["lines"], "subtotal": q["subtotal"], "gst": q["gst"],
         "total": q["total"], "amount_paid": 0, "status": "pending_payment" if paid_needed else "confirmed",
         "payment_status": "pending" if paid_needed else "not_required", "notes": body.notes,
         "idempotency_key": body.idempotency_key, "assigned_to": "", "history": [{"at": now_iso(), "event": "created"}],
         "created_at": now_iso()}
    try:
        await db.bookings.insert_one(b)
    except DuplicateKeyError:
        b = await db.bookings.find_one({"idempotency_key": body.idempotency_key}, {"_id": 0})
        return await booking_with_payment(b, user)
    b.pop("_id", None)
    if not paid_needed:
        await on_booking_confirmed(b)
    await audit(user, "booking_created", "booking", b["id"], {"total": b["total"]})
    return await booking_with_payment(b, user)


async def booking_with_payment(b: dict, user: dict) -> dict:
    if b["status"] != "pending_payment":
        return {"booking": b, "payment": None}
    if b["created_at"] < (now() - timedelta(minutes=PENDING_HOLD_MINUTES)).isoformat():
        await db.bookings.update_one({"id": b["id"], "status": "pending_payment"},
                                     {"$set": {"status": "expired", "payment_status": "expired"}})
        raise HTTPException(410, "This booking hold expired. Please choose a slot again.")
    order = await create_order(user, "booking", b["id"], b["total"], "booking:" + b["id"], f"{b['service_name']} on {b['date']}")
    await db.bookings.update_one({"id": b["id"]}, {"$set": {"order_id": order["id"]}})
    return {"booking": b, "payment": checkout_payload(order, user)}


@api.post("/bookings/{bid}/pay")
async def retry_booking_payment(bid: str, user: dict = Depends(current_user)):
    b = await db.bookings.find_one({"id": bid, "user_id": user["id"]}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    return await booking_with_payment(b, user)


async def on_booking_confirmed(b: dict):
    when = f"{date.fromisoformat(b['date']).strftime('%a, %d %b')} at {b['slot']}"
    await notify(b["user_id"], "booking_confirmed", "Booking confirmed",
                 f"{b['service_name']} on {when}. Booking ID {b['code']}.", f"/bookings/{b['id']}", dedupe=f"confirm:{b['id']}")


@api.get("/bookings")
async def my_bookings(user: dict = Depends(current_user)):
    await expire_stale_pending()
    items = await db.bookings.find({"user_id": user["id"], "status": {"$ne": "expired"}}, {"_id": 0, "idempotency_key": 0}) \
        .sort([("date", -1), ("slot", -1)]).to_list(200)
    today = today_ist().isoformat()
    upcoming = [b for b in items if b["status"] in ("confirmed", "pending_payment", "in_progress") and b["date"] >= today]
    upcoming.sort(key=lambda b: (b["date"], b["slot"]))
    past = [b for b in items if b not in upcoming]
    return {"upcoming": upcoming, "past": past}


async def booking_policy(b: dict) -> dict:
    s = await get_settings()
    cancel_h, resched_h = s["cancel_cutoff_hours"], s["reschedule_cutoff_hours"]
    if b.get("membership_id"):
        m = await db.memberships.find_one({"id": b["membership_id"]}, {"plan_snapshot": 1})
        ps = (m or {}).get("plan_snapshot", {})
        cancel_h = ps.get("cancel_cutoff_hours", cancel_h)
        resched_h = ps.get("reschedule_cutoff_hours", resched_h)
    hours_left = (slot_datetime(b["date"], b["slot"]) - now()).total_seconds() / 3600
    active = b["status"] == "confirmed"
    return {"can_cancel": active and hours_left >= cancel_h, "can_reschedule": active and hours_left >= resched_h,
            "cancel_cutoff_hours": cancel_h, "reschedule_cutoff_hours": resched_h}


@api.get("/bookings/{bid}")
async def booking_detail(bid: str, user: dict = Depends(current_user)):
    b = await db.bookings.find_one({"id": bid, "user_id": user["id"]}, {"_id": 0, "idempotency_key": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    order = await db.orders.find_one({"id": b.get("order_id")}, {"_id": 0, "status": 1, "razorpay_payment_id": 1, "amount": 1}) if b.get("order_id") else None
    return {**b, "payment": order, "policy": await booking_policy(b)}


class RescheduleIn(BaseModel):
    date: str
    slot: str


@api.post("/bookings/{bid}/cancel")
async def cancel_booking(bid: str, user: dict = Depends(current_user)):
    b = await db.bookings.find_one({"id": bid, "user_id": user["id"]}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    if b["status"] == "pending_payment":
        await db.bookings.update_one({"id": bid}, {"$set": {"status": "cancelled", "payment_status": "abandoned"}})
        return {"ok": True}
    pol = await booking_policy(b)
    if not pol["can_cancel"]:
        raise HTTPException(400, f"Bookings can be cancelled up to {pol['cancel_cutoff_hours']} hours before the visit. Please contact support.")
    upd = {"status": "cancelled", "cancelled_at": now_iso(), "cancelled_by": "customer"}
    if b.get("amount_paid", 0) > 0:
        upd["refund_status"] = "requested"
    await db.bookings.update_one({"id": bid}, {"$set": upd, "$push": {"history": {"at": now_iso(), "event": "cancelled by customer"}}})
    msg = "Your visit was cancelled." + (" Your refund has been requested." if upd.get("refund_status") else "") + \
          (" The membership visit has been returned to your balance." if b.get("covered") else "")
    await notify(user["id"], "booking_update", "Booking cancelled", f"{b['code']}: {msg}", f"/bookings/{bid}")
    await audit(user, "booking_cancelled", "booking", bid)
    return {"ok": True}


@api.post("/bookings/{bid}/reschedule")
async def reschedule_booking(bid: str, body: RescheduleIn, user: dict = Depends(current_user)):
    b = await db.bookings.find_one({"id": bid, "user_id": user["id"]}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    pol = await booking_policy(b)
    if not pol["can_reschedule"]:
        raise HTTPException(400, f"Bookings can be rescheduled up to {pol['reschedule_cutoff_hours']} hours before the visit.")
    service = await db.services.find_one({"id": b["service_id"]}, {"_id": 0})
    if not await slot_is_free(service, body.date, body.slot):
        raise HTTPException(409, "That slot is not available. Please pick another time.")
    if b.get("membership_id"):
        m = await db.memberships.find_one({"id": b["membership_id"]})
        if m and body.date > m["end_date"]:
            raise HTTPException(400, f"Covered visits must be on or before {m['end_date']}.")
    await db.bookings.update_one({"id": bid}, {"$set": {"date": body.date, "slot": body.slot},
                                               "$push": {"history": {"at": now_iso(), "event": f"rescheduled to {body.date} {body.slot}"}}})
    await notify(user["id"], "booking_update", "Booking rescheduled", f"{b['code']} is now on {body.date} at {body.slot}.", f"/bookings/{bid}")
    return {"ok": True}


# ================================================================== MEMBERSHIP
class PurchaseIn(BaseModel):
    plan_id: str
    household_id: str
    idempotency_key: str = Field(min_length=8, max_length=128)


@api.get("/membership")
async def my_membership(user: dict = Depends(current_user)):
    m = await active_membership(user["id"])
    history = await db.memberships.find({"user_id": user["id"]}, {"_id": 0}).sort("start_date", -1).to_list(20)
    if not m:
        return {"membership": None, "history": history}
    mv = await membership_view(m)
    hh = await db.households.find_one({"id": m.get("household_id")}, {"_id": 0})
    svc = {s["id"]: s["name"] async for s in db.services.find({}, {"id": 1, "name": 1})}
    bookings = await db.bookings.find({"membership_id": m["id"], "status": {"$ne": "expired"}}, {"_id": 0}).sort("date", -1).to_list(50)
    addon_ops = await db.addons.find({"active": True, "service_ids": {"$in": m["plan_snapshot"].get("included_service_ids", [])}},
                                     {"_id": 0, "id": 1, "name": 1, "price": 1}).to_list(10)
    return {"membership": {**mv, "household": hh,
                           "included_services": [{"id": i, "name": svc.get(i, "Service")} for i in m["plan_snapshot"].get("included_service_ids", [])]},
            "bookings": bookings, "addon_opportunities": addon_ops, "history": history}


@api.post("/memberships/purchase")
async def purchase_membership(body: PurchaseIn, user: dict = Depends(current_user)):
    plan = await db.plans.find_one({"id": body.plan_id, "active": True}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "This plan is not available")
    hh = await db.households.find_one({"id": body.household_id, "user_id": user["id"], "archived": {"$ne": True}})
    if not hh:
        raise HTTPException(404, "Household not found")
    current = await active_membership(user["id"])
    renewal = False
    if current:
        if current["plan_id"] != plan["id"]:
            raise HTTPException(409, "You already have an active membership. Contact support to change plans.")
        if (date.fromisoformat(current["end_date"]) - today_ist()).days > int(plan.get("renewal_window_days", 7)):
            raise HTTPException(409, f"Renewal opens {plan.get('renewal_window_days', 7)} days before your membership ends.")
        renewal = True
    gst = r2(plan["price"] * plan.get("gst_rate", 0) / 100)
    total = r2(plan["price"] + gst)
    intent = {"plan_id": plan["id"], "household_id": hh["id"], "renewal": renewal, "membership_id": current["id"] if current else None}
    idem = f"membership:{user['id']}:{body.idempotency_key}"
    if total <= 0:
        m = await activate_membership(user["id"], intent, None, "app")
        return {"membership": m, "payment": None}
    order = await create_order(user, "membership", plan["id"], total, idem, f"{plan['name']}{' renewal' if renewal else ''}")
    await db.orders.update_one({"id": order["id"]}, {"$set": {"intent": intent}})
    return {"membership": None, "payment": checkout_payload(order, user),
            "summary": {"plan": plan["name"], "price": plan["price"], "gst": gst, "total": total, "renewal": renewal}}


async def activate_membership(user_id: str, intent: dict, order_id: str | None, source: str) -> dict:
    plan = await db.plans.find_one({"id": intent["plan_id"]}, {"_id": 0})
    days = int(plan.get("duration_days", 30))
    visits = int(plan.get("visits_per_cycle", 1))
    if order_id:
        done = await db.memberships.find_one({"$or": [{"activation_order_id": order_id}, {"renewal_order_ids": order_id}]}, {"_id": 0})
        if done:
            return done
    if intent.get("renewal") and intent.get("membership_id"):
        m = await db.memberships.find_one({"id": intent["membership_id"]}, {"_id": 0})
        new_end = (date.fromisoformat(m["end_date"]) + timedelta(days=days)).isoformat()
        res = await db.memberships.update_one(
            {"id": m["id"], "renewal_order_ids": {"$ne": order_id}},
            {"$set": {"end_date": new_end, "status": "active"}, "$inc": {"visits_total": visits, "renewals": 1},
             "$push": {"renewal_order_ids": order_id, "history": {"at": now_iso(), "event": f"renewed until {new_end}"}}})
        if res.modified_count:
            await notify(user_id, "membership", "Membership renewed", f"{plan['name']} is renewed until {new_end}.", "/(tabs)/membership")
        return clean(await db.memberships.find_one({"id": m["id"]}))
    start = today_ist()
    m = {"id": uid(), "user_id": user_id, "household_id": intent["household_id"], "plan_id": plan["id"],
         "plan_snapshot": {k: plan.get(k) for k in ("name", "description", "price", "gst_rate", "duration_days", "visits_per_cycle",
                                                     "included_service_ids", "complimentary", "benefits", "terms", "renewal_rule",
                                                     "cancel_cutoff_hours", "reschedule_cutoff_hours", "household_bound")},
         "status": "active", "start_date": start.isoformat(), "end_date": (start + timedelta(days=days - 1)).isoformat(),
         "visits_total": visits, "visits_used_offset": 0, "renewals": 0, "renewal_order_ids": [], "source": source,
         "concierge_enabled": True, "history": [{"at": now_iso(), "event": "activated"}], "created_at": now_iso()}
    if order_id:
        m["activation_order_id"] = order_id
    try:
        await db.memberships.insert_one(m)
    except DuplicateKeyError:
        return clean(await db.memberships.find_one({"activation_order_id": order_id}))
    m.pop("_id", None)
    await notify(user_id, "membership", "Welcome to your membership",
                 f"{plan['name']} is active until {m['end_date']}. Tez, your personal concierge, is now available.", "/(tabs)/membership")
    await audit({"id": user_id}, "membership_activated", "membership", m["id"], {"source": source})
    return m


# ================================================================== PAYMENTS
class VerifyIn(BaseModel):
    razorpay_payment_id: str = Field(min_length=6, max_length=64)
    razorpay_order_id: str = Field(min_length=6, max_length=64)
    razorpay_signature: str = Field(min_length=16, max_length=256)


async def fulfil_order(order: dict) -> dict:
    if order["kind"] == "booking":
        b = await db.bookings.find_one({"id": order["ref_id"]}, {"_id": 0})
        res = await db.bookings.update_one({"id": b["id"], "status": {"$in": ["pending_payment", "expired"]}},
                                           {"$set": {"status": "confirmed", "payment_status": "paid", "amount_paid": order["amount"]},
                                            "$push": {"history": {"at": now_iso(), "event": "payment verified"}}})
        b = await db.bookings.find_one({"id": b["id"]}, {"_id": 0, "idempotency_key": 0})
        if res.modified_count:
            await on_booking_confirmed(b)
        return {"kind": "booking", "booking": b}
    m = await activate_membership(order["user_id"], order["intent"], order["id"], "app")
    return {"kind": "membership", "membership": m}


@api.post("/payments/verify")
async def verify_payment(body: VerifyIn, user: dict = Depends(current_user)):
    order = await db.orders.find_one({"razorpay_order_id": body.razorpay_order_id, "user_id": user["id"]}, {"_id": 0})
    if not order:
        raise HTTPException(404, "Payment not found")
    _, secret = razorpay_keys()
    expected = hmac.new(secret.encode(), f"{order['razorpay_order_id']}|{body.razorpay_payment_id}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, body.razorpay_signature):
        await db.orders.update_one({"id": order["id"]}, {"$set": {"last_error": "invalid_signature"}})
        raise HTTPException(400, "We could not verify this payment. If money was deducted it will be reconciled automatically.")
    await db.orders.update_one({"id": order["id"], "status": {"$ne": "PAID"}},
                               {"$set": {"status": "PAID", "razorpay_payment_id": body.razorpay_payment_id, "paid_at": now_iso()}})
    order = await db.orders.find_one({"id": order["id"]}, {"_id": 0})
    result = await fulfil_order(order)
    await notify(user["id"], "payment", "Payment received", f"₹{order['amount']:.2f} received for {order['description']}.", "",
                 push=False, dedupe=f"paid:{order['id']}")
    return {"ok": True, **result}


class FailedIn(BaseModel):
    razorpay_order_id: str
    reason: str = ""


@api.post("/payments/failed")
async def payment_failed(body: FailedIn, user: dict = Depends(current_user)):
    await db.orders.update_one({"razorpay_order_id": body.razorpay_order_id, "user_id": user["id"], "status": {"$ne": "PAID"}},
                               {"$set": {"status": "FAILED", "last_error": body.reason[:200]}})
    return {"ok": True}


@api.post("/payments/webhook")
async def razorpay_webhook(request: Request, x_razorpay_signature: str = Header(default=""), x_razorpay_event_id: str = Header(default="")):
    secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(503, "Webhook not configured")
    raw = await request.body()
    if not hmac.compare_digest(hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), x_razorpay_signature):
        raise HTTPException(400, "Invalid signature")
    try:
        await db.webhook_events.insert_one({"event_id": x_razorpay_event_id or hashlib.sha256(raw).hexdigest(), "at": now_iso()})
    except DuplicateKeyError:
        return {"ok": True, "duplicate": True}
    payload = json.loads(raw)
    if payload.get("event") == "payment.captured":
        p = payload["payload"]["payment"]["entity"]
        order = await db.orders.find_one({"razorpay_order_id": p.get("order_id")}, {"_id": 0})
        if order:
            await db.orders.update_one({"id": order["id"], "status": {"$ne": "PAID"}},
                                       {"$set": {"status": "PAID", "razorpay_payment_id": p["id"], "paid_at": now_iso()}})
            await fulfil_order(await db.orders.find_one({"id": order["id"]}, {"_id": 0}))
    return {"ok": True}


# ================================================================== NOTIFICATIONS
@api.get("/notifications")
async def my_notifications(user: dict = Depends(current_user)):
    return await db.notifications.find({"user_id": user["id"]}, {"_id": 0, "dedupe": 0}).sort("created_at", -1).to_list(100)


@api.post("/notifications/read-all")
async def read_all(user: dict = Depends(current_user)):
    await db.notifications.update_many({"user_id": user["id"], "read": False}, {"$set": {"read": True}})
    return {"ok": True}


# ================================================================== TEZ CONCIERGE
TEZ_TOPICS = {
    "includes": "What does my membership include?",
    "visits": "Do I have a visit remaining?",
    "next": "When is my next booking?",
    "complimentary": "What complimentary services do I get?",
    "renewal": "When does my membership expire?",
    "how_to_book": "How do I book a visit?",
    "history": "Show my recent visits",
}


async def tez_member(user: dict) -> dict:
    m = await active_membership(user["id"])
    if not m or not m.get("concierge_enabled", True):
        raise HTTPException(403, "MEMBER_ONLY")
    return await membership_view(m)


def fmt_date(ds: str) -> str:
    return date.fromisoformat(ds).strftime("%a, %d %b %Y")


async def tez_answer(user: dict, mv: dict, topic: str) -> dict:
    first = user["name"].split()[0]
    plan = mv["plan_snapshot"]
    book = {"label": "Book a visit", "href": "/(tabs)/book"}
    today = today_ist().isoformat()
    upcoming = await db.bookings.find({"user_id": user["id"], "status": "confirmed", "date": {"$gte": today}}, {"_id": 0}) \
        .sort([("date", 1), ("slot", 1)]).to_list(5)
    svc = {s["id"]: s["name"] async for s in db.services.find({}, {"id": 1, "name": 1})}
    included = ", ".join(svc.get(i, "Service") for i in plan.get("included_service_ids", [])) or "your selected services"
    comp = plan.get("complimentary") or []
    if topic == "includes":
        text = (f"{first}, your {plan['name']} includes {plan.get('visits_per_cycle', 1)} visit(s) of {included} every "
                f"{plan.get('duration_days', 30)} days.")
        if comp:
            text += " You also get " + ", ".join(c["name"] for c in comp) + " as complimentary benefits."
        if plan.get("benefits"):
            text += " Other perks: " + "; ".join(plan["benefits"]) + "."
        links = [{"label": "Open membership", "href": "/(tabs)/membership"}]
    elif topic == "visits":
        if mv["status"] == "paused":
            text, links = "Your membership is currently paused, so visits can't be booked right now. Our team can help resume it.", []
        elif mv["visits_remaining"] > 0:
            text = (f"Yes — you have {mv['visits_remaining']} of {mv['visits_total']} visit(s) left, valid until {fmt_date(mv['end_date'])}."
                    " You can check available slots in the booking section.")
            links = [book]
        else:
            text = f"You've used all {mv['visits_total']} visit(s) for this period. Your next visits arrive when your membership renews on {fmt_date(mv['end_date'])}."
            links = [{"label": "Renew membership", "href": "/(tabs)/membership"}]
    elif topic == "next":
        if upcoming:
            b = upcoming[0]
            text = f"Your next visit is {b['service_name']} on {fmt_date(b['date'])} at {b['slot']} (booking {b['code']})."
            links = [{"label": "View booking", "href": f"/bookings/{b['id']}"}]
        else:
            text = "You don't have a confirmed booking right now."
            text += " You have a visit available — pick a slot that suits you." if mv["visits_remaining"] > 0 else ""
            links = [book]
    elif topic == "complimentary":
        text = ("Your plan includes: " + "; ".join(f"{c['name']}" + (f" — {c['description']}" if c.get("description") else "") for c in comp) + "."
                if comp else "Your current plan doesn't include complimentary services.")
        text += " Message our team on WhatsApp to arrange it." if comp else ""
        links = []
    elif topic == "renewal":
        text = f"Your {plan['name']} is valid until {fmt_date(mv['end_date'])} ({max(mv['days_left'], 0)} days left)."
        if plan.get("renewal_rule"):
            text += " " + plan["renewal_rule"]
        links = [{"label": "Membership & renewal", "href": "/(tabs)/membership"}]
    elif topic == "how_to_book":
        text = ("I can't book for you, but it takes a minute: open the Book tab, choose the service, your household and a free slot. "
                "Covered visits are free; only add-ons are charged.")
        links = [book]
    else:
        past = await db.bookings.find({"user_id": user["id"], "status": "completed"}, {"_id": 0}).sort("date", -1).to_list(3)
        text = ("Your recent visits: " + "; ".join(f"{b['service_name']} on {fmt_date(b['date'])}" for b in past) + "."
                if past else "You don't have completed visits yet.")
        links = [{"label": "All bookings", "href": "/bookings"}]
    return {"text": text, "links": links}


@api.get("/tez/context")
async def tez_context(user: dict = Depends(current_user)):
    mv = await tez_member(user)
    s = await get_settings()
    msgs = await db.tez_messages.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(60)
    msgs.reverse()
    if not msgs:
        msgs = [{"id": "intro", "role": "tez", "text": f"Hi {user['name'].split()[0]}! {s['concierge_intro']}", "links": [], "created_at": now_iso()}]
    return {"membership": {k: mv[k] for k in ("plan_name", "visits_remaining", "visits_total", "end_date", "status", "days_left")},
            "topics": [{"id": k, "label": v} for k, v in TEZ_TOPICS.items()], "messages": msgs,
            "whatsapp_available": bool(s["whatsapp_number"]), "concierge_hours": s["concierge_hours"],
            "knowledge": s.get("knowledge", [])}


class TezAskIn(BaseModel):
    topic: Optional[str] = None
    text: Optional[str] = Field(default=None, max_length=1000)


@api.post("/tez/message")
async def tez_message(body: TezAskIn, request: Request, user: dict = Depends(current_user)):
    rate_limit(request, f"tez:{user['id']}", 40, 600)
    mv = await tez_member(user)
    s = await get_settings()
    if body.topic and body.topic in TEZ_TOPICS:
        q, ans, wa = TEZ_TOPICS[body.topic], await tez_answer(user, mv, body.topic), None
    elif body.text and body.text.strip():
        q = body.text.strip()
        ctx = [f"Customer: {user['name']} ({user['mobile']})", f"Plan: {mv['plan_name']}, {mv['visits_remaining']} visit(s) left, valid till {mv['end_date']}"]
        nb = await db.bookings.find_one({"user_id": user["id"], "status": "confirmed", "date": {"$gte": today_ist().isoformat()}},
                                        {"_id": 0, "code": 1, "date": 1, "slot": 1}, sort=[("date", 1)])
        if nb:
            ctx.append(f"Next booking: {nb['code']} on {nb['date']} {nb['slot']}")
        message = f"Hi TezHelp, {q}\n\n— " + "\n".join(ctx)
        if s["whatsapp_number"]:
            num = "".join(ch for ch in s["whatsapp_number"] if ch.isdigit())
            wa = f"https://wa.me/{num}?text={urllib.parse.quote(message)}"
            ans = {"text": "I've prepared your message with your membership details. Tap below to send it on WhatsApp — a TezHelp care specialist will reply there"
                           f" ({s['concierge_hours']}).", "links": []}
        else:
            wa = None
            ans = {"text": "Our WhatsApp concierge line isn't set up yet. Please reach us from Profile → Help & support.", "links": [{"label": "Help & support", "href": "/support"}]}
        await db.tez_handoffs.insert_one({"id": uid(), "user_id": user["id"], "customer_name": user["name"], "text": q, "created_at": now_iso()})
    else:
        raise HTTPException(400, "Type a message or pick a topic")
    t = now_iso()
    user_msg = {"id": uid(), "user_id": user["id"], "role": "user", "text": q, "links": [], "created_at": t}
    tez_msg = {"id": uid(), "user_id": user["id"], "role": "tez", "text": ans["text"], "links": ans["links"], "whatsapp_url": wa,
               "topic": body.topic, "created_at": now_iso()}
    await db.tez_messages.insert_many([dict(user_msg), dict(tez_msg)])
    return {"messages": [clean(user_msg), clean(tez_msg)]}


@api.delete("/tez/messages")
async def tez_clear(user: dict = Depends(current_user)):
    await db.tez_messages.delete_many({"user_id": user["id"]})
    return {"ok": True}


# ================================================================== SEED + APP
async def seed():
    await get_settings()
    # The owner's admin account; any other seeded placeholder admin is deactivated.
    mobile = normalize_mobile(os.environ["PRIMARY_ADMIN_MOBILE"])
    pin = os.environ["PRIMARY_ADMIN_PIN"]
    admin = await db.users.find_one({"mobile": mobile})
    if not admin:
        await db.users.insert_one({"id": uid(), "name": "TezHelp Admin", "mobile": mobile, "email": None,
                                   "pin_hash": hash_pin(pin), "role": "admin", "status": "active",
                                   "source": "seed", "notif_prefs": {}, "session_version": 0, "created_at": now_iso()})
    elif not check_pin(pin, admin.get("pin_hash")) or admin.get("role") != "admin" or admin.get("status") != "active":
        await db.users.update_one({"id": admin["id"]}, {"$set": {"pin_hash": hash_pin(pin), "role": "admin", "status": "active"}})
    await db.users.update_many({"source": "seed", "role": "admin", "mobile": {"$ne": mobile}},
                               {"$set": {"status": "inactive"}, "$inc": {"session_version": 1}})
    if await db.services.count_documents({}) == 0:
        sid = uid()
        await db.services.insert_one({
            "id": sid, "name": "Bathroom Care", "category": "Bathroom",
            "description": "Professional bathroom care designed to keep bathrooms clean, hygienic and maintained.",
            "price": 338, "gst_rate": 18, "duration_mins": 60, "unit_label": "per bathroom",
            "image_url": "https://images.unsplash.com/photo-1754574741164-a41418029cfb?crop=entropy&cs=srgb&fm=jpg&q=85&w=1200",
            "includes": ["Machine-assisted scrubbing of floor & walls", "Toilet, basin & taps descaled and disinfected",
                         "Shower area, glass & fittings cleaned", "Mirror, cabinets & exhaust wiped"],
            "instructions": "Please keep the bathroom free of personal items and ensure water supply is available.",
            "active": True, "one_time_enabled": True, "min_lead_hours": 3, "slot_capacity": 0, "available_weekdays": [0, 1, 2, 3, 4, 5, 6],
            "blocked_dates": [], "sort": 1, "created_at": now_iso()})
        await db.addons.insert_one({"id": uid(), "name": "Additional bathroom", "description": "Add another bathroom to the same visit.",
                                    "price": 338, "gst_rate": 18, "duration_mins": 45, "max_qty": 4, "service_ids": [sid], "plan_ids": [],
                                    "member_only": False, "active": True, "sort": 1, "created_at": now_iso()})
        await db.plans.insert_one({
            "id": uid(), "name": "TezHelp Membership", "description": "Recurring bathroom care on a schedule that works for you.",
            "price": 299, "gst_rate": 18, "duration_days": 30, "billing_label": "month", "visits_per_cycle": 1,
            "included_service_ids": [sid], "complimentary": [{"name": "Kitchen Care", "description": "Complimentary kitchen care where available"}],
            "benefits": ["Priority slots", "Personal Tez concierge", "Consistent, trained professionals"],
            "terms": "Billed every 30 days in advance. Unused visits do not carry over to the next period.",
            "renewal_rule": "Renew from the Membership tab up to 7 days before it ends; new visits are added when you renew.",
            "renewal_window_days": 7, "cancel_cutoff_hours": 4, "reschedule_cutoff_hours": 4, "household_bound": True,
            "active": True, "sort": 1, "created_at": now_iso()})


async def reminder_loop():
    while True:
        try:
            await expire_stale_pending()
            await run_reminders()
        except Exception as e:
            logger.error(f"reminders failed: {e}")
        await asyncio.sleep(1800)


app.include_router(api)
from fastapi.staticfiles import StaticFiles  # noqa: E402
app.mount("/api/mascot", StaticFiles(directory=str(ROOT_DIR / "static" / "mascot")), name="mascot")
app.include_router(admin_router)
app.include_router(clerk_router)
app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

import logging as _logging  # noqa
_logging.basicConfig(level=_logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")


@app.on_event("startup")
async def startup():
    await ensure_indexes()
    await seed()
    app.state.reminder_task = asyncio.create_task(reminder_loop())


@app.on_event("shutdown")
async def shutdown():
    app.state.reminder_task.cancel()
    with suppress(asyncio.CancelledError):
        await app.state.reminder_task
    client.close()
