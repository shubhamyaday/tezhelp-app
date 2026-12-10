import asyncio
import hashlib
import hmac
import json
import os
import urllib.parse
from contextlib import suppress
from datetime import date, timedelta
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.errors import DuplicateKeyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware

try:
    from backend.core import *  # noqa
    from backend.auth_routes import auth_router, normalize_email, public_user
    from backend.seed import ensure_indexes, seed
    from backend.push import register_device
    from backend.admin import admin_router, run_reminders
    from backend.csv_import import csv_router
    from backend.tez import tez_router
    from backend.membership_engine import activate_membership, membership_router
    from backend.te.routes import include_te, te_deliver_reminders, te_startup
    from backend.home_engine import home_loop_pass, include_home
    from backend.home_plan import apply_addon_order, home_plan_router
    from backend.price_breakup import booking_breakup
    from backend.booking_series import (activate_for as activate_series_for, create_pending as create_pending_series, link_occurrence,
                                        propose_series_visits, recurring_info, series_router)
    from backend.home_engine.service import ensure_home_indexes, ensure_home_plan_drafts
except ModuleNotFoundError:
    from core import *  # noqa
    from auth_routes import auth_router, normalize_email, public_user
    from seed import ensure_indexes, seed
    from push import register_device
    from admin import admin_router, run_reminders
    from csv_import import csv_router
    from tez import tez_router
    from membership_engine import activate_membership, membership_router
    from te.routes import include_te, te_deliver_reminders, te_startup
    from home_engine import home_loop_pass, include_home
    from home_plan import apply_addon_order, home_plan_router
    from price_breakup import booking_breakup
    from booking_series import (activate_for as activate_series_for, create_pending as create_pending_series, link_occurrence,
                                propose_series_visits, recurring_info, series_router)
    from home_engine.service import ensure_home_indexes, ensure_home_plan_drafts

app = FastAPI(title="Tez API")


@app.get("/health", include_in_schema=False)
@app.head("/health", include_in_schema=False)
async def health():
    return {"status": "ok"}


api = APIRouter(prefix="/api")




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
    if "email" in upd:
        upd["email"] = normalize_email(upd["email"])
        if upd["email"] and await db.users.find_one({"email": upd["email"], "id": {"$ne": user["id"]}}):
            raise HTTPException(409, "This email is already used by another account")
    if upd:
        await db.users.update_one({"id": user["id"]}, {"$set": upd})
    fresh = await db.users.find_one({"id": user["id"]})
    return {**public_user(clean(dict(fresh))), "has_pin": bool(fresh.get("pin_hash"))}


class PushIn(BaseModel):
    platform: str
    device_token: str


@api.post("/register-push", status_code=201)
async def register_push(body: PushIn, user: dict = Depends(current_user)):
    await register_device(user["id"], body.platform, body.device_token)
    return {"status": "registered"}


# ================================================================== CATALOG (public)
async def member_unit_price(service: dict) -> float:
    """The ONE member price rule, used for bookings, the catalog and (via home_plan.unit_price) memberships: the price set on the service,
    else the default member discount % from the rate card off the list price, never below the service's floor and never above list."""
    from home_plan import rate_card, unit_floor
    list_price = float(service["price"])
    if service.get("member_price") not in (None, "", 0):
        return min(float(service["member_price"]), list_price)
    card = await rate_card()
    low = max(r2(list_price * (1 - card["member_discount_pct"] / 100)), unit_floor(service, float(card.get("min_unit_price") or 0)))
    return min(low, list_price)


def public_service(s: dict) -> dict:
    out = {k: s.get(k) for k in ("id", "name", "description", "category", "price", "gst_rate", "duration_mins", "min_units", "max_units",
                                  "image_url", "includes", "instructions", "one_time_enabled", "unit_label", "sort", "member_price", "coming_soon", "allow_repeat")}
    from_gst = float(s.get("gst_rate") or 0)
    # what the customer is shown: GST included. `price` / `member_price` stay ex-GST for every calculation.
    out["price_incl_gst"] = round(float(s.get("price") or 0) * (1 + from_gst / 100) + 1e-9, 2)
    if s.get("member_price") is not None:
        out["member_price_incl_gst"] = round(float(s["member_price"]) * (1 + from_gst / 100) + 1e-9, 2)
    return out


@api.get("/catalog/services")
async def catalog_services():
    # Active services are bookable; coming-soon services are listed but cannot be booked.
    items = await db.services.find({"$or": [{"active": True}, {"coming_soon": True}]}, {"_id": 0}).sort("sort", 1).to_list(100)
    ratings = await ratings_map()
    return [public_service({**s, "member_price": await member_unit_price(s), "coming_soon": not s.get("active") and bool(s.get("coming_soon"))}) | ratings.get(s["id"], {"rating_avg": None, "rating_count": 0})
            for s in items]


@api.get("/catalog/services/{sid}")
async def catalog_service(sid: str, user: dict | None = Depends(optional_user)):
    s = await db.services.find_one({"id": sid, "active": True}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Service not available")
    m = await active_membership(user["id"]) if user else None
    addons = await eligible_addons(s, m)
    return {**public_service({**s, "member_price": await member_unit_price(s)}), "addons": addons}


async def eligible_addons(service: dict, membership: dict | None) -> list[dict]:
    out = []
    async for a in db.addons.find({"active": True, "service_ids": service["id"]}, {"_id": 0}).sort("sort", 1):
        if a.get("member_only") and not membership:
            continue
        if a.get("plan_ids") and (not membership or membership["plan_id"] not in a["plan_ids"]):
            if a.get("member_only"):
                continue
        out.append({k: a.get(k) for k in ("id", "name", "description", "price", "gst_rate", "duration_mins", "max_qty", "member_only")}
                   | {"price_incl_gst": round(float(a.get("price") or 0) * (1 + float(a.get("gst_rate") or 0) / 100) + 1e-9, 2)})
    return out


@api.get("/catalog/plans")
async def catalog_plans():
    try:
        from backend.membership_engine import custom_rules, quote_membership
    except ModuleNotFoundError:
        from membership_engine import custom_rules, quote_membership
    plans = await db.plans.find({"active": True, "archived": {"$ne": True}}, {"_id": 0}).sort("sort", 1).to_list(50)
    ok = []
    for p in plans:
        try:
            p["quote"] = await quote_membership(p["id"], None)
            ok.append(p)
        except Exception as e:  # a misconfigured plan must never break the catalogue
            logger.error(f"plan {p['id']} quote failed: {e}")
    plans = ok
    svc = {s["id"]: s["name"] async for s in db.services.find({}, {"id": 1, "name": 1})}
    try:
        from backend.home_plan import rate_card, unit_kind
    except ModuleNotFoundError:
        from home_plan import rate_card, unit_kind
    card = await rate_card()
    freqs = [{"key": k, "label": v["label"], "visits_per_month": v["visits_per_month"]} for k, v in card["frequencies"].items()]
    full = {s["id"]: s async for s in db.services.find({"active": True}, {"_id": 0})}
    for p in plans:
        # services in this plan the customer can fit to their home (bathrooms, kitchens): what the plan covers and how many units are allowed
        p["customizable_units"] = [{"service_id": e["service_id"], "name": e["name"], "unit_label": e.get("unit_label") or "unit", "kind": unit_kind(full[e["service_id"]]),
                                    "covered_units": e["units_per_visit"], "covered_visits_per_month": e["visits_per_month"],
                                    "max_units": int(full[e["service_id"]].get("max_units") or 10)}
                                   for e in p["quote"]["entitlements"] if e["service_id"] in full and unit_kind(full[e["service_id"]]) in ("bathrooms", "kitchens", "rooms")]
        p["extras_frequencies"] = freqs
        p["build_your_own"] = not p["quote"]["entitlements"]
        if p["build_your_own"]:     # no default services or visits: the customer picks them, and the price is just the sum of their choices
            allow = set((await custom_rules())["service_ids"] or full.keys())
            p["customizable_units"] = [{"service_id": s["id"], "name": s["name"], "unit_label": s.get("unit_label") or "unit", "kind": unit_kind(s),
                                        "covered_units": 0, "covered_visits_per_month": 0, "max_units": int(s.get("max_units") or 10)}
                                       for s in sorted(full.values(), key=lambda x: x.get("sort", 0)) if s["id"] in allow]
        p["included_services"] = [{"id": i, "name": svc.get(i, "Service")} for i in p.get("included_service_ids", [])]
        p["gst_amount"] = p["quote"]["gst"]
        p["total"] = p["quote"]["due_today"]
    return plans


@api.get("/catalog/availability/{sid}")
async def catalog_availability(sid: str, user: dict | None = Depends(optional_user)):
    s = await db.services.find_one({"id": sid, "active": True}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Service not available")
    m = await active_membership(user["id"]) if user else None
    return await availability(s, member=bool(m and m["status"] == "active"))      # members are shown slots that regular customers can't have


@api.get("/app-config")
async def app_config():
    s = await get_settings()
    kid, _ = razorpay_keys()
    return {k: s[k] for k in ("support_phone", "support_email", "whatsapp_number", "terms_text", "privacy_text",
                              "concierge_name", "concierge_hours", "cancel_cutoff_hours", "platform_fee", "platform_fee_gst_rate")} | {"payments_enabled": bool(kid)}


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
    map_link: str = Field(default="", max_length=500)        # the customer's own Google Maps pin, so the partner reaches the right door


def _household_data(body) -> dict:
    """The household fields to store: a checked map link, and the pin read from it."""
    try:
        from backend.geo import clean_map_link, with_pin
    except ModuleNotFoundError:
        from geo import clean_map_link, with_pin
    d = body.model_dump()
    try:
        d["map_link"] = clean_map_link(d.get("map_link", ""))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return with_pin(d)


@api.get("/households")
async def list_households(user: dict = Depends(current_user)):
    return await db.households.find({"user_id": user["id"], "archived": {"$ne": True}}, {"_id": 0}).to_list(50)


@api.post("/households")
async def create_household(body: HouseholdIn, user: dict = Depends(current_user)):
    if await db.households.count_documents({"user_id": user["id"], "archived": {"$ne": True}}) >= 10:
        raise HTTPException(400, "You can save up to 10 households")
    h = {"id": uid(), "user_id": user["id"], **_household_data(body), "created_at": now_iso()}
    await db.households.insert_one(h)
    return clean(h)


@api.put("/households/{hid}")
async def update_household(hid: str, body: HouseholdIn, user: dict = Depends(current_user)):
    h = await db.households.find_one({"id": hid, "user_id": user["id"]})
    if not h:
        raise HTTPException(404, "Household not found")
    data = _household_data(body)
    # address changes on a household with an active membership go to admin approval
    locked = await db.memberships.find_one({"household_id": hid, "status": {"$in": ["active", "paused"]}})
    restricted = {k: data[k] for k in ("flat", "society", "address", "locality", "city", "pincode") if data[k] != h.get(k)}
    if locked and restricted:
        for k in restricted:
            data.pop(k)
        await db.households.update_one({"id": hid}, {"$set": {**data, "pending_change": {**restricted, "requested_at": now_iso()}}})
        await audit(user, "household_change_requested", "household", hid, restricted)
        await sync_bookings(db, hid)                        # the map pin and notes apply now; the address itself waits for approval
        return {**clean(await db.households.find_one({"id": hid})), "approval_required": True}
    await db.households.update_one({"id": hid}, {"$set": data})
    await sync_bookings(db, hid)                            # upcoming visits follow the corrected home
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
    frequency: Literal["once", "weekly", "biweekly"] = "once"
    series_id: Optional[str] = Field(default=None, max_length=64)
    service_id: str
    household_id: str
    addons: List[AddonSel] = []
    units: int = Field(default=1, ge=1, le=50)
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
    is_member = bool(m and m["status"] == "active")
    covered, note, mv = False, "", None
    if m and body.use_membership and m.get("plan_snapshot", {}).get("included_service_ids"):  # legacy visit-based plans
        mv = await membership_view(m)
        plan = m.get("plan_snapshot", {})
        if service["id"] not in plan.get("included_service_ids", []):
            note = "This service is not included in your membership."
        elif m["status"] != "active":
            note = "Your membership is paused."
        elif next((e["visits_remaining"] for e in mv["entitlements"] if e["service_id"] == service["id"]), mv["visits_remaining"]) <= 0:
            note = "You have used all visits of this service for this period."
        elif body.date and (nxt := await gap_conflict(m, service["id"], float(next((e.get("visits_per_month") or 0 for e in mv["entitlements"] if e["service_id"] == service["id"]), 0)), body.date)):
            gap = min_gap_days(float(next((e.get("visits_per_month") or 0 for e in mv["entitlements"] if e["service_id"] == service["id"]), 0)))
            note = f"Your plan covers one visit every {gap} days, so visits can't be booked back to back. Your next covered visit can be on {nxt} or later."
        elif body.date and body.date > m["end_date"]:
            note = f"Your membership is valid until {m['end_date']}. Pick an earlier date to use a covered visit."
        elif plan.get("household_bound", True) and m.get("household_id") and m["household_id"] != household["id"]:
            note = "Your membership covers a different household."
        else:
            covered = True
            note = "Covered by your membership."
    if not covered and not service.get("one_time_enabled", True):
        raise HTTPException(400, note or "This service is available to members only.")
    lo, hi = int(service.get("min_units") or 1), int(service.get("max_units") or 10)
    if not lo <= body.units <= hi:
        raise HTTPException(400, f"Choose between {lo} and {hi} {service.get('unit_label') or 'units'}")
    unit = service.get("unit_label") or "unit"
    covered_units = 0
    if covered:
        ent = next((e for e in mv["entitlements"] if e["service_id"] == service["id"]), None)
        covered_units = min(body.units, int((ent or {}).get("units_per_visit", 1)))
    eligible = {a["id"]: a for a in await eligible_addons(service, m)}
    for sel in body.addons:
        a = eligible.get(sel.id)
        if not a:
            raise HTTPException(400, "One of the selected add-ons is not available")
        if sel.qty > int(a.get("max_qty") or 1):
            raise HTTPException(400, f"Maximum quantity for {a['name']} is {a.get('max_qty') or 1}")
    settings = await get_settings()
    fee, fee_gst = float(settings.get("platform_fee") or 0), float(settings.get("platform_fee_gst_rate") or 0)
    credits = await addon_credits(m if is_member else None, body.date)
    left = credits["remaining"]
    free_by_addon: dict[str, int] = {}
    for sel in sorted(body.addons, key=lambda x: -float(eligible[x.id]["price"])):   # the most valuable add-on gets the free credit first
        n = min(left, sel.qty)
        if n:
            free_by_addon[sel.id], left = n, left - n

    list_price = float(service["price"])
    member_unit = await member_unit_price(service)

    def price_lines(member: bool) -> list[dict]:
        price = member_unit if member else list_price
        out = [line(f"{service['name']} · {covered_units or body.units} {unit}(s)", price, covered_units or body.units,
                    service.get("gst_rate", 0), "service", covered, service["id"], list_price)]
        if covered and body.units > covered_units:
            out.append(line(f"Extra {unit}(s) beyond membership", price, body.units - covered_units, service.get("gst_rate", 0), "extra_units", False, service["id"], list_price))
        for sel in body.addons:
            a = eligible[sel.id]
            free = free_by_addon.get(sel.id, 0) if member and is_member else 0
            if free:
                out.append(line(f"{a['name']} (free with your plan)", a["price"], free, a.get("gst_rate", 0), "addon", True, a["id"], a["price"]))
            if sel.qty > free:
                out.append(line(a["name"], a["price"], sel.qty - free, a.get("gst_rate", 0), "addon", False, a["id"], a["price"]))
        if not member and fee > 0:
            out.append(line("Platform fee", fee, 1, fee_gst, "platform_fee", False, "platform_fee", fee))
        return out

    lines = price_lines(is_member)
    member_total = None if is_member else totals(price_lines(True))["total"]
    q = totals(lines)
    if body.frequency != "once" and service.get("allow_repeat") is False:
        raise HTTPException(400, "This service can only be booked once at a time.")
    return {**q, "breakup": booking_breakup(lines, q["total"]), "recurring": recurring_info(body.frequency), "service": public_service({**service, "member_price": member_unit}), "household": household, "covered": covered,
            "membership_note": note, "membership_id": m["id"] if covered else None,
            "visits_remaining": mv["visits_remaining"] if mv else None, "units": body.units, "is_member": is_member,
            "free_addons": sum(free_by_addon.values()), "addon_credits": {**credits, "remaining_after": left},
            "member_total": member_total, "member_savings": r2(q["total"] - member_total) if member_total is not None else 0,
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
    svc = await db.services.find_one({"id": body.service_id}, {"_id": 0})
    if not await slot_is_free(svc, body.date, body.slot, member=q["is_member"]):
        raise HTTPException(409, "That slot was just taken. Please pick another time.")
    paid_needed = q["total"] > 0
    if paid_needed:
        razorpay_client()  # fail before holding a slot when payments are not configured
    b = {"id": uid(), "code": booking_code(), "user_id": user["id"], "customer_name": user["name"], "customer_mobile": user["mobile"],
         "household_id": q["household"]["id"], "household_snapshot": q["household"], "service_id": body.service_id,
         "service_name": q["service"]["name"], "type": "membership" if q["covered"] else "one_time",
         "membership_id": q["membership_id"], "covered": q["covered"], "date": body.date, "slot": body.slot,
         "duration_mins": q["duration_mins"], "lines": q["lines"], "breakup": q["breakup"], "incentive_per_unit": float(svc.get("incentive_per_unit") or 0), "is_member": bool(q["is_member"]), "subtotal": q["subtotal"], "gst": q["gst"],
         "total": q["total"], "amount_paid": 0, "status": "pending_payment" if paid_needed else "confirmed",
         "payment_status": "pending" if paid_needed else "not_required", "notes": body.notes,
         "idempotency_key": body.idempotency_key, "assigned_to": "", "history": [{"at": now_iso(), "event": "created"}],
         "frequency": body.frequency, "is_member": q["is_member"], "created_at": now_iso()}
    if q["free_addons"]:
        b.update({"free_addons": q["free_addons"], "credit_membership_id": (await active_membership(user["id"]))["id"],
                  "credit_cycle_start": q["addon_credits"]["cycle_start"]})
    if body.series_id:
        await link_occurrence(user, body.series_id, body.date)
        b["series_id"] = body.series_id
    try:
        await insert_reserved(b, svc)                  # holds a specific partner for the slot, so a paid booking always has someone
    except DuplicateKeyError:
        b = await db.bookings.find_one({"idempotency_key": body.idempotency_key}, {"_id": 0})
        return await booking_with_payment(b, user)
    b.pop("_id", None)
    if body.frequency != "once":
        sid = await create_pending_series(user, body, b, body.frequency)
        await db.bookings.update_one({"id": b["id"]}, {"$set": {"series_id": sid}})
        b["series_id"] = sid
    if not paid_needed:
        await on_booking_confirmed(b)
        b = await db.bookings.find_one({"id": b["id"]}, {"_id": 0})  # include the auto-assigned partner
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
    try:
        await activate_series_for(b)
    except Exception as e:
        logger.error(f"series activation failed for {b['id']}: {e}")
    try:
        await auto_assign(b)
    except Exception as e:  # assignment must never block a confirmed booking
        logger.error(f"auto-assign failed for {b['id']}: {e}")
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
    try:
        from backend.site_otp import customer_code_view
    except ModuleNotFoundError:
        from site_otp import customer_code_view
    extras = await db.booking_extras.find({"booking_id": bid, "status": {"$ne": "pending_admin"}}, {"_id": 0}).sort("created_at", 1).to_list(50)
    return {**{k: v for k, v in b.items() if k != "site_otp"}, "payment": order, "policy": await booking_policy(b), "start_code": customer_code_view(b), "extras": extras}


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
    if b.get("assigned_to"):
        await notify(b["assigned_to"], "booking_update", "Job cancelled", f"{b['service_name']} on {b['date']} at {b['slot']} was cancelled by the customer.", "/partner")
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
    if not await slot_is_free(service, body.date, body.slot, member=is_member_booking(b)):
        raise HTTPException(409, "That slot is not available. Please pick another time.")
    if b.get("membership_id"):
        m = await db.memberships.find_one({"id": b["membership_id"]})
        if m and body.date > m["end_date"]:
            raise HTTPException(400, f"Covered visits must be on or before {m['end_date']}.")
    await db.bookings.update_one({"id": bid}, {"$set": {"date": body.date, "slot": body.slot},
                                               "$push": {"history": {"at": now_iso(), "event": f"rescheduled to {body.date} {body.slot}"}}})
    await notify(user["id"], "booking_update", "Booking rescheduled", f"{b['code']} is now on {body.date} at {body.slot}.", f"/bookings/{bid}")
    await recheck_assignment(bid)
    return {"ok": True}


# ================================================================== MEMBERSHIP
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
    if order["kind"] == "membership_addon":
        m = await apply_addon_order(order)
        return {"kind": "membership_addon", "membership": m}
    if order["kind"] == "booking_extra":
        try:
            from backend.job_site import apply_extra_order
        except ModuleNotFoundError:
            from job_site import apply_extra_order
        return {"kind": "booking_extra", **(await apply_extra_order(order))}
    if order["kind"] == "lead_extra":
        try:
            from backend.lead_extras import apply_lead_extra_order
        except ModuleNotFoundError:
            from lead_extras import apply_lead_extra_order
        return {"kind": "lead_extra", **(await apply_lead_extra_order(order))}
    if order["kind"] == "vendor_quote":
        try:
            from backend.vendors import apply_quote_order
        except ModuleNotFoundError:
            from vendors import apply_quote_order
        return {"kind": "vendor_quote", **(await apply_quote_order(order))}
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


@api.post("/webhooks/razorpay")
@api.post("/payments/webhook")
async def razorpay_webhook(request: Request, x_razorpay_signature: str = Header(default=""), x_razorpay_event_id: str = Header(default="")):
    secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(503, "Webhook not configured")
    raw = await request.body()
    if not hmac.compare_digest(hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), x_razorpay_signature):
        raise HTTPException(400, "Invalid signature")
    event_id = x_razorpay_event_id or hashlib.sha256(raw).hexdigest()
    if await db.webhook_events.find_one({"event_id": event_id}):
        return {"ok": True, "duplicate": True}
    try:
        payload = json.loads(raw)
        if not isinstance(payload.get("payload"), dict):
            raise ValueError
    except ValueError:
        raise HTTPException(400, "Malformed webhook")
    # Handlers are idempotent; the event is marked processed only after success so Razorpay retries aren't lost.
    result = await process_webhook(payload)
    with suppress(DuplicateKeyError):
        await db.webhook_events.insert_one({"event_id": event_id, "at": now_iso()})
    return result


async def process_webhook(payload: dict) -> dict:
    if payload.get("event", "").startswith("subscription."):
        try:
            from backend.membership_engine import handle_subscription_event
        except ModuleNotFoundError:
            from membership_engine import handle_subscription_event
        await handle_subscription_event(payload)
        return {"ok": True}
    if payload.get("event") == "payment.captured" and not payload["payload"].get("payment", {}).get("entity", {}).get("order_id"):
        return {"ok": True}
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


# ================================================================== SEED + APP
async def reminder_loop():
    while True:
        try:
            await expire_stale_pending()
            await auto_resume_due()
            await settle_due()
            await run_schedules()
            await run_reminders()
            if await feature_on("tez_ai"):
                await te_deliver_reminders()
            if await feature_on("home_profile"):
                await home_loop_pass()
            await propose_series_visits()
        except Exception as e:
            logger.error(f"reminders failed: {e}")
        await asyncio.sleep(1800)


app.include_router(api)
from fastapi.staticfiles import StaticFiles  # noqa: E402
app.mount("/api/mascot", StaticFiles(directory=str(ROOT_DIR / "static" / "mascot")), name="mascot")
app.include_router(admin_router)
try:
    from backend.member_visits import visits_router
except ModuleNotFoundError:
    from member_visits import visits_router
app.include_router(visits_router)
app.include_router(csv_router)
app.include_router(tez_router)
app.include_router(membership_router)
app.include_router(auth_router)
try:
    from backend.uploads import uploads_router, init_storage
except ModuleNotFoundError:
    from uploads import uploads_router, init_storage
app.include_router(uploads_router)
try:
    from backend.extras import extras_router, ratings_map
except ModuleNotFoundError:
    from extras import extras_router, ratings_map
app.include_router(extras_router)
try:
    from backend.partners import partners_router, auto_assign, recheck_assignment
    from backend.vendors import vendors_router
    from backend.vendor_ops import ops_router, vendor_job_loop
    from backend.vendor_agent import agent_router, agent_loop
    from backend.ops_center import center_router
    from backend.booking_desk import desk_router
    from backend.my_activity import activity_router
    from backend.membership_included import included_router
    from backend.membership_rollover import settle_due
    from backend.household_sync import sync_bookings
    from backend.membership_pause import auto_resume_due, pause_router
    from backend.membership_schedule import gap_conflict, min_gap_days, run_schedules, schedule_router
    from backend.features import FeatureGate, features_router, on as feature_on
    from backend.vendor_calendar import cal_router
    from backend.vendor_chat import chat_router
    from backend.partner_ops import pjobs_router, partner_job_loop
    from backend.push_routes import push_router
    from backend.vendor_money import money_router
    from backend.reports import reports_router
    from backend.data_export import export_router
except ModuleNotFoundError:
    from partners import partners_router, auto_assign, recheck_assignment
    from vendors import vendors_router
    from vendor_ops import ops_router, vendor_job_loop
    from vendor_agent import agent_router, agent_loop
    from ops_center import center_router
    from booking_desk import desk_router
    from my_activity import activity_router
    from membership_included import included_router
    from membership_rollover import settle_due
    from household_sync import sync_bookings
    from membership_pause import auto_resume_due, pause_router
    from membership_schedule import gap_conflict, min_gap_days, run_schedules, schedule_router
    from features import FeatureGate, features_router, on as feature_on
    from vendor_calendar import cal_router
    from vendor_chat import chat_router
    from partner_ops import pjobs_router, partner_job_loop
    from push_routes import push_router
    from vendor_money import money_router
    from reports import reports_router
    from data_export import export_router
app.include_router(partners_router)
app.include_router(cal_router)
app.include_router(chat_router)
try:
    from backend.job_site import site_router
except ModuleNotFoundError:
    from job_site import site_router
app.include_router(site_router)
try:
    from backend.crew import crew_router
except ModuleNotFoundError:
    from crew import crew_router
app.include_router(crew_router)
try:
    from backend.crew_jobs import crew_jobs_router
except ModuleNotFoundError:
    from crew_jobs import crew_jobs_router
app.include_router(crew_jobs_router)
try:
    from backend.lead_extras import lead_extras_router
except ModuleNotFoundError:
    from lead_extras import lead_extras_router
app.include_router(lead_extras_router)
try:
    from backend.office_leads import office_leads_router
except ModuleNotFoundError:
    from office_leads import office_leads_router
app.include_router(office_leads_router)
try:
    from backend.b2b import b2b_router
except ModuleNotFoundError:
    from b2b import b2b_router
app.include_router(b2b_router)
try:
    from backend.b2b_attendance import attendance_router
except ModuleNotFoundError:
    from b2b_attendance import attendance_router
app.include_router(attendance_router)
try:
    from backend.b2b_checklist import checklist_router
except ModuleNotFoundError:
    from b2b_checklist import checklist_router
app.include_router(checklist_router)
try:
    from backend.b2b_tickets import tickets_router
    from backend.b2b_billing import billing_router
    from backend.b2b_reports import reports_router
    from backend.b2b_staff import staff_router
    from backend.b2b_alerts import alerts_router, alert_loop
    from backend.b2b_qr import qr_router
    from backend.b2b_portal import portal_router
    from backend.b2b_zones import zones_router
    from backend.web_push import webpush_router
    from backend.b2b_replace import replace_router
except ModuleNotFoundError:
    from b2b_tickets import tickets_router
    from b2b_billing import billing_router
    from b2b_reports import reports_router
    from b2b_staff import staff_router
    from b2b_alerts import alerts_router, alert_loop
    from b2b_qr import qr_router
    from b2b_portal import portal_router
    from b2b_zones import zones_router
    from web_push import webpush_router
    from b2b_replace import replace_router
app.include_router(tickets_router)
app.include_router(billing_router)
app.include_router(reports_router)
app.include_router(staff_router)
app.include_router(alerts_router)
app.include_router(qr_router)
app.include_router(portal_router)
app.include_router(zones_router)
app.include_router(webpush_router)
app.include_router(replace_router)
try:
    from backend.warranty import warranty_router
except ModuleNotFoundError:
    from warranty import warranty_router
app.include_router(warranty_router)
try:
    from backend.revenue import revenue_router
except ModuleNotFoundError:
    from revenue import revenue_router
app.include_router(revenue_router)
try:
    from backend.partner_pay import pay_router
except ModuleNotFoundError:
    from partner_pay import pay_router
app.include_router(pay_router)
try:
    from backend.finance import finance_router
except ModuleNotFoundError:
    from finance import finance_router
app.include_router(finance_router)
try:
    from backend.payout_hub import hub_router
except ModuleNotFoundError:
    from payout_hub import hub_router
app.include_router(hub_router)
try:
    from backend.agent_cost import agent_router as cost_router      # not "agent_router": that name is the vendor agent's (imported above)
except ModuleNotFoundError:
    from agent_cost import agent_router as cost_router
try:
    from backend.partner_salary import salary_router
except ModuleNotFoundError:
    from partner_salary import salary_router
app.include_router(salary_router)
app.include_router(cost_router)
app.include_router(vendors_router)
app.include_router(ops_router)
app.include_router(agent_router)
app.include_router(center_router)
app.include_router(desk_router)
app.include_router(activity_router)
app.include_router(included_router)
app.include_router(features_router)
app.include_router(pause_router)
app.include_router(schedule_router)
app.include_router(pjobs_router)
app.include_router(push_router)
app.include_router(money_router)
app.include_router(reports_router)
app.include_router(export_router)
include_te(app)  # Tez, the AI home agent: /api/te/* and /api/admin/te/*
app.include_router(series_router)
app.include_router(home_plan_router)
include_home(app)  # Home Management Engine: /api/home/* and /api/admin/home/*
app.add_middleware(FeatureGate)
app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

import logging as _logging  # noqa
_logging.basicConfig(level=_logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")


@app.on_event("startup")
async def startup():
    await ensure_indexes()
    await seed()
    try:
        await te_startup(db)
    except Exception as e:  # Te's indexes must never stop the rest of the app from starting
        logger.error(f"Te index setup failed: {e}")
    try:
        await ensure_home_indexes()
        await ensure_home_plan_drafts()
    except Exception as e:
        logger.error(f"home plan drafts failed: {e}")
    if os.environ.get("STORAGE_BACKEND", "emergent").strip().lower() == "emergent":
        try:
            await run_in_threadpool(init_storage)
        except Exception as e:
            logger.error(f"object storage init failed: {e}")
    # The reminder, vendor-job, partner-job and Tez-agent loops run inside this process. Run them on exactly one instance:
    # set BACKGROUND_JOBS=false on any extra copies of the backend.
    # Unset means on. A value that is not clearly "true" (a typo like "fasle") turns them OFF: failing quiet is safer than acting on live data twice.
    _bj = os.environ.get("BACKGROUND_JOBS")
    if _bj is not None and _bj.strip().lower() not in ("1", "true", "yes", "on", "0", "false", "no", "off"):
        logger.error(f"BACKGROUND_JOBS={_bj!r} is not recognised; background jobs are OFF. Use true or false.")
    if _bj is None or _bj.strip().lower() in ("1", "true", "yes", "on"):
        app.state.reminder_task = asyncio.create_task(reminder_loop())
        app.state.vendor_job_task = asyncio.create_task(vendor_job_loop())
        app.state.vendor_agent_task = asyncio.create_task(agent_loop())
        app.state.partner_job_task = asyncio.create_task(partner_job_loop())
        app.state.office_alert_task = asyncio.create_task(alert_loop())


@app.on_event("shutdown")
async def shutdown():
    for name in ("reminder_task", "vendor_job_task", "vendor_agent_task", "partner_job_task", "office_alert_task"):
        task = getattr(app.state, name, None)
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    client.close()
