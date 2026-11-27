"""Admin API: dashboard, customers, households, catalog, memberships, bookings, settings, CSV import, reminders."""
import csv
import io
import urllib.parse
from datetime import date, timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

admin_router = APIRouter(prefix="/api/admin")
A = Depends(admin_user)


# ------------------------------------------------------------------ dashboard
@admin_router.get("/stats")
async def stats(admin: dict = A):
    today = today_ist().isoformat()
    month_start = today_ist().replace(day=1).isoformat()
    b = db.bookings
    paid = [o async for o in db.orders.find({"status": "PAID"}, {"amount": 1, "kind": 1, "paid_at": 1})]
    sources = {}
    async for u in db.users.find({"role": "customer"}, {"source": 1}):
        sources[u.get("source", "app")] = sources.get(u.get("source", "app"), 0) + 1
    soon = (today_ist() + timedelta(days=7)).isoformat()
    return {
        "customers": await db.users.count_documents({"role": "customer"}),
        "pending_activation": await db.users.count_documents({"role": "customer", "status": "pending_activation"}),
        "active_memberships": await db.memberships.count_documents({"status": "active", "end_date": {"$gte": today}}),
        "paused_memberships": await db.memberships.count_documents({"status": "paused"}),
        "renewals_due_7d": await db.memberships.count_documents({"status": "active", "end_date": {"$gte": today, "$lte": soon}}),
        "renewals_done": await db.memberships.count_documents({"renewals": {"$gt": 0}}),
        "one_time_bookings": await b.count_documents({"type": "one_time", "status": {"$nin": ["expired", "pending_payment"]}}),
        "membership_bookings": await b.count_documents({"type": "membership", "status": {"$nin": ["expired", "pending_payment"]}}),
        "upcoming_bookings": await b.count_documents({"status": "confirmed", "date": {"$gte": today}}),
        "today_bookings": await b.count_documents({"status": {"$in": ["confirmed", "in_progress"]}, "date": today}),
        "completed_bookings": await b.count_documents({"status": "completed"}),
        "cancelled_bookings": await b.count_documents({"status": "cancelled"}),
        "refunds_pending": await b.count_documents({"refund_status": "requested"}),
        "household_changes_pending": await db.households.count_documents({"pending_change": {"$exists": True}}),
        "revenue_total": r2(sum(o["amount"] for o in paid)),
        "revenue_month": r2(sum(o["amount"] for o in paid if (o.get("paid_at") or "") >= month_start)),
        "revenue_membership": r2(sum(o["amount"] for o in paid if o["kind"] == "membership")),
        "revenue_bookings": r2(sum(o["amount"] for o in paid if o["kind"] == "booking")),
        "acquisition_sources": sources,
        "payments_configured": bool(razorpay_keys()[0]),
    }


# ------------------------------------------------------------------ customers
class CustomerIn(BaseModel):
    name: str
    mobile: str
    email: Optional[str] = None
    status: Optional[str] = None


@admin_router.get("/customers")
async def customers(q: str = "", status: str = "", admin: dict = A):
    f: dict = {"role": "customer"}
    if status:
        f["status"] = status
    if q:
        f["$or"] = [{"name": {"$regex": q, "$options": "i"}}, {"mobile": {"$regex": q.replace("+", r"\+")}}]
    items = await db.users.find(f, {"_id": 0, "pin_hash": 0}).sort("created_at", -1).to_list(300)
    for u in items:
        m = await db.memberships.find_one({"user_id": u["id"], "status": {"$in": ["active", "paused"]}}, {"plan_snapshot.name": 1, "status": 1})
        u["membership"] = {"plan": m["plan_snapshot"]["name"], "status": m["status"]} if m else None
    return items


@admin_router.post("/customers")
async def create_customer(body: CustomerIn, admin: dict = A):
    mobile = normalize_mobile(body.mobile)
    if await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "A customer with this mobile number already exists")
    u = {"id": uid(), "name": body.name.strip(), "mobile": mobile, "email": body.email or None, "pin_hash": None,
         "role": "customer", "status": "pending_activation", "source": "admin", "notif_prefs": {}, "session_version": 0,
         "created_at": now_iso()}
    await db.users.insert_one(u)
    await audit(admin, "customer_created", "user", u["id"])
    return clean(u)


@admin_router.get("/customers/{cid}")
async def customer_detail(cid: str, admin: dict = A):
    u = await db.users.find_one({"id": cid}, {"_id": 0, "pin_hash": 0})
    if not u:
        raise HTTPException(404, "Customer not found")
    return {"customer": u,
            "households": await db.households.find({"user_id": cid}, {"_id": 0}).to_list(50),
            "memberships": await db.memberships.find({"user_id": cid}, {"_id": 0}).sort("start_date", -1).to_list(50),
            "bookings": await db.bookings.find({"user_id": cid}, {"_id": 0, "idempotency_key": 0}).sort("date", -1).to_list(100),
            "payments": await db.orders.find({"user_id": cid}, {"_id": 0, "idempotency_key": 0}).sort("created_at", -1).to_list(100)}


@admin_router.patch("/customers/{cid}")
async def update_customer(cid: str, body: CustomerIn, admin: dict = A):
    u = await db.users.find_one({"id": cid, "role": "customer"})
    if not u:
        raise HTTPException(404, "Customer not found")
    upd: dict[str, Any] = {"name": body.name.strip(), "email": body.email or None}
    mobile = normalize_mobile(body.mobile)
    if mobile != u["mobile"]:
        if await db.users.find_one({"mobile": mobile}):
            raise HTTPException(409, "Mobile number already in use")
        upd.update({"mobile": mobile, "mobile_verified": False})
    if body.status in ("active", "inactive", "pending_activation") and body.status != u["status"]:
        if body.status == "active" and not u.get("pin_hash"):
            raise HTTPException(400, "The customer must activate their account and set a PIN themselves")
        upd["status"] = body.status
        upd["session_version"] = u.get("session_version", 0) + 1
    await db.users.update_one({"id": cid}, {"$set": upd})
    await audit(admin, "customer_updated", "user", cid, {k: v for k, v in upd.items() if k != "session_version"})
    return clean(await db.users.find_one({"id": cid}))


@admin_router.post("/customers/{cid}/invite")
async def invite_customer(cid: str, admin: dict = A):
    u = await db.users.find_one({"id": cid})
    if not u:
        raise HTTPException(404, "Customer not found")
    text = (f"Hi {u['name'].split()[0]}, your TezHelp account is ready. Download the Tez app, tap 'Activate account', "
            f"verify your mobile {u['mobile']} with the OTP and set your 4-digit PIN.")
    await db.users.update_one({"id": cid}, {"$set": {"invited_at": now_iso()}, "$inc": {"invite_count": 1}})
    await audit(admin, "invite_sent", "user", cid)
    digits = "".join(c for c in u["mobile"] if c.isdigit())
    return {"message": text, "whatsapp_url": f"https://wa.me/{digits}?text={urllib.parse.quote(text)}",
            "sms_url": f"sms:{u['mobile']}?body={urllib.parse.quote(text)}"}


# ------------------------------------------------------------------ households
class AdminHouseholdIn(BaseModel):
    user_id: str
    name: str = "Home"
    flat: str
    society: str
    address: str = ""
    locality: str
    city: str = "Gurugram"
    pincode: str = ""
    access_instructions: str = ""
    bathrooms: int = 1
    preferences: str = ""


@admin_router.get("/households")
async def households(q: str = "", admin: dict = A):
    f = {"$or": [{"society": {"$regex": q, "$options": "i"}}, {"locality": {"$regex": q, "$options": "i"}}]} if q else {}
    items = await db.households.find(f, {"_id": 0}).sort("created_at", -1).to_list(300)
    names = {u["id"]: u["name"] async for u in db.users.find({}, {"id": 1, "name": 1})}
    for h in items:
        h["customer_name"] = names.get(h["user_id"], "")
    return items


@admin_router.post("/households")
async def admin_create_household(body: AdminHouseholdIn, admin: dict = A):
    if not await db.users.find_one({"id": body.user_id}):
        raise HTTPException(404, "Customer not found")
    h = {"id": uid(), **body.model_dump(), "created_at": now_iso()}
    await db.households.insert_one(h)
    await audit(admin, "household_created", "household", h["id"])
    return clean(h)


@admin_router.put("/households/{hid}")
async def admin_update_household(hid: str, body: AdminHouseholdIn, admin: dict = A):
    res = await db.households.update_one({"id": hid}, {"$set": body.model_dump()})
    if not res.matched_count:
        raise HTTPException(404, "Household not found")
    await audit(admin, "household_updated", "household", hid)
    return clean(await db.households.find_one({"id": hid}))


@admin_router.post("/households/{hid}/change/{decision}")
async def household_change(hid: str, decision: str, admin: dict = A):
    h = await db.households.find_one({"id": hid})
    if not h or not h.get("pending_change"):
        raise HTTPException(404, "No pending change")
    change = {k: v for k, v in h["pending_change"].items() if k != "requested_at"}
    if decision == "approve":
        await db.households.update_one({"id": hid}, {"$set": change, "$unset": {"pending_change": ""}})
        await notify(h["user_id"], "account", "Address update approved", "Your household address change has been approved.", "/households")
    else:
        await db.households.update_one({"id": hid}, {"$unset": {"pending_change": ""}})
        await notify(h["user_id"], "account", "Address update declined", "Please contact support about your household address change.", "/households")
    await audit(admin, f"household_change_{decision}", "household", hid, change)
    return {"ok": True}


# ------------------------------------------------------------------ catalog CRUD
FIELDS = {
    "services": {"name": str, "description": str, "category": str, "price": float, "gst_rate": float, "duration_mins": int,
                 "image_url": str, "includes": list, "instructions": str, "active": bool, "one_time_enabled": bool,
                 "min_lead_hours": int, "slot_capacity": int, "available_weekdays": list, "blocked_dates": list,
                 "unit_label": str, "sort": int},
    "addons": {"name": str, "description": str, "price": float, "gst_rate": float, "duration_mins": int, "max_qty": int,
               "service_ids": list, "plan_ids": list, "member_only": bool, "active": bool, "sort": int},
    "plans": {"name": str, "description": str, "price": float, "gst_rate": float, "duration_days": int, "billing_label": str,
              "visits_per_cycle": int, "included_service_ids": list, "complimentary": list, "benefits": list, "terms": str,
              "renewal_rule": str, "renewal_window_days": int, "cancel_cutoff_hours": int, "reschedule_cutoff_hours": int,
              "household_bound": bool, "active": bool, "sort": int},
}
REQUIRED = {"services": ["name", "price"], "addons": ["name", "price"], "plans": ["name", "price", "duration_days", "visits_per_cycle"]}


def coerce(entity: str, data: dict) -> dict:
    out = {}
    for k, t in FIELDS[entity].items():
        if k not in data or data[k] is None:
            continue
        v = data[k]
        try:
            if t is bool:
                out[k] = bool(v)
            elif t is list:
                out[k] = v if isinstance(v, list) else [x.strip() for x in str(v).split("\n") if x.strip()]
            elif t in (int, float):
                out[k] = t(v)
                if out[k] < 0:
                    raise ValueError
            else:
                out[k] = str(v).strip()
        except (TypeError, ValueError):
            raise HTTPException(400, f"Invalid value for {k}")
    if "complimentary" in out:
        out["complimentary"] = [c if isinstance(c, dict) else {"name": str(c), "description": ""} for c in out["complimentary"]]
    if "gst_rate" in out and out["gst_rate"] > 28:
        raise HTTPException(400, "GST rate looks too high")
    return out


def check_entity(entity: str):
    if entity not in FIELDS:
        raise HTTPException(404, "Unknown entity")


@admin_router.get("/catalog/{entity}")
async def list_entity(entity: str, admin: dict = A):
    check_entity(entity)
    return await db[entity].find({}, {"_id": 0}).sort("sort", 1).to_list(200)


@admin_router.post("/catalog/{entity}")
async def create_entity(entity: str, body: dict, admin: dict = A):
    check_entity(entity)
    data = coerce(entity, body)
    for r in REQUIRED[entity]:
        if r not in data or data[r] in ("", None):
            raise HTTPException(400, f"{r} is required")
    doc = {"id": uid(), "active": True, "sort": 99, **data, "created_at": now_iso()}
    await db[entity].insert_one(doc)
    await audit(admin, f"{entity}_created", entity, doc["id"])
    return clean(doc)


@admin_router.put("/catalog/{entity}/{eid}")
async def update_entity(entity: str, eid: str, body: dict, admin: dict = A):
    check_entity(entity)
    data = coerce(entity, body)
    res = await db[entity].update_one({"id": eid}, {"$set": {**data, "updated_at": now_iso()}})
    if not res.matched_count:
        raise HTTPException(404, "Not found")
    await audit(admin, f"{entity}_updated", entity, eid, {k: v for k, v in data.items() if not isinstance(v, list)})
    return clean(await db[entity].find_one({"id": eid}))


# ------------------------------------------------------------------ memberships
class AdminMembershipIn(BaseModel):
    user_id: str
    household_id: str
    plan_id: str
    start_date: Optional[str] = None
    visits_used: int = 0


async def create_admin_membership(admin: dict | None, body: AdminMembershipIn, source: str) -> dict:
    if await db.memberships.find_one({"user_id": body.user_id, "status": {"$in": ["active", "paused"]}, "end_date": {"$gte": today_ist().isoformat()}}):
        raise HTTPException(409, "Customer already has an active membership")
    plan = await db.plans.find_one({"id": body.plan_id}, {"_id": 0})
    hh = await db.households.find_one({"id": body.household_id, "user_id": body.user_id})
    if not plan or not hh:
        raise HTTPException(404, "Plan or household not found")
    start = date.fromisoformat(body.start_date) if body.start_date else today_ist()
    days = int(plan.get("duration_days", 30))
    m = {"id": uid(), "user_id": body.user_id, "household_id": body.household_id, "plan_id": plan["id"],
         "plan_snapshot": {k: plan.get(k) for k in ("name", "description", "price", "gst_rate", "duration_days", "visits_per_cycle",
                                                     "included_service_ids", "complimentary", "benefits", "terms", "renewal_rule",
                                                     "cancel_cutoff_hours", "reschedule_cutoff_hours", "household_bound")},
         "status": "active", "start_date": start.isoformat(), "end_date": (start + timedelta(days=days - 1)).isoformat(),
         "visits_total": int(plan.get("visits_per_cycle", 1)), "visits_used_offset": max(0, body.visits_used), "renewals": 0,
         "renewal_order_ids": [], "source": source, "concierge_enabled": True,
         "history": [{"at": now_iso(), "event": f"activated by {source}"}], "created_at": now_iso()}
    await db.memberships.insert_one(m)
    await notify(body.user_id, "membership", "Membership active", f"{plan['name']} is active until {m['end_date']}.", "/(tabs)/membership", push=False)
    await audit(admin, "membership_created", "membership", m["id"], {"source": source})
    return clean(m)


@admin_router.get("/memberships")
async def memberships(status: str = "", admin: dict = A):
    f = {"status": status} if status else {}
    items = await db.memberships.find(f, {"_id": 0}).sort("created_at", -1).to_list(300)
    names = {u["id"]: (u["name"], u["mobile"]) async for u in db.users.find({}, {"id": 1, "name": 1, "mobile": 1})}
    out = []
    for m in items:
        m = await refresh_membership_status(m)
        mv = await membership_view(m)
        mv["customer_name"], mv["customer_mobile"] = names.get(m["user_id"], ("", ""))
        out.append(mv)
    return out


@admin_router.post("/memberships")
async def admin_membership(body: AdminMembershipIn, admin: dict = A):
    return await create_admin_membership(admin, body, "admin")


class MembershipAction(BaseModel):
    action: str  # pause | resume | cancel | renew | adjust_visits
    visits_delta: int = 0


@admin_router.post("/memberships/{mid}/action")
async def membership_action(mid: str, body: MembershipAction, admin: dict = A):
    m = await db.memberships.find_one({"id": mid}, {"_id": 0})
    if not m:
        raise HTTPException(404, "Membership not found")
    a = body.action
    ev = {"at": now_iso(), "event": f"{a} by admin"}
    if a == "pause" and m["status"] == "active":
        upd = {"$set": {"status": "paused"}}
    elif a == "resume" and m["status"] == "paused":
        upd = {"$set": {"status": "active"}}
    elif a == "cancel" and m["status"] in ("active", "paused"):
        upd = {"$set": {"status": "cancelled", "cancelled_at": now_iso()}}
    elif a == "renew" and m["status"] in ("active", "paused", "expired"):
        days = int(m["plan_snapshot"].get("duration_days", 30))
        base = max(date.fromisoformat(m["end_date"]), today_ist() - timedelta(days=1))
        upd = {"$set": {"end_date": (base + timedelta(days=days)).isoformat(), "status": "active"},
               "$inc": {"visits_total": int(m["plan_snapshot"].get("visits_per_cycle", 1)), "renewals": 1}}
    elif a == "adjust_visits" and body.visits_delta:
        upd = {"$inc": {"visits_total": body.visits_delta}}
    else:
        raise HTTPException(400, "This action is not allowed for the membership's current status")
    upd["$push"] = {"history": ev}
    await db.memberships.update_one({"id": mid}, upd)
    m2 = await db.memberships.find_one({"id": mid}, {"_id": 0})
    await notify(m["user_id"], "membership", "Membership updated",
                 {"pause": "Your membership is paused.", "resume": "Your membership is active again.",
                  "cancel": "Your membership has been cancelled.", "renew": f"Your membership is renewed until {m2['end_date']}.",
                  "adjust_visits": "Your visit balance has been updated."}[a], "/(tabs)/membership")
    await audit(admin, f"membership_{a}", "membership", mid, {"visits_delta": body.visits_delta})
    return await membership_view(m2)


# ------------------------------------------------------------------ bookings
@admin_router.get("/bookings")
async def admin_bookings(status: str = "", type: str = "", date_from: str = "", date_to: str = "", q: str = "", admin: dict = A):
    await expire_stale_pending()
    f: dict = {"status": {"$ne": "expired"}}
    if status:
        f["status"] = status
    if type:
        f["type"] = type
    if date_from or date_to:
        f["date"] = {**({"$gte": date_from} if date_from else {}), **({"$lte": date_to} if date_to else {})}
    if q:
        f["$or"] = [{"code": {"$regex": q, "$options": "i"}}, {"customer_name": {"$regex": q, "$options": "i"}},
                    {"customer_mobile": {"$regex": q.replace("+", r"\+")}}]
    return await db.bookings.find(f, {"_id": 0, "idempotency_key": 0}).sort([("date", -1), ("slot", -1)]).to_list(300)


@admin_router.get("/bookings/{bid}")
async def admin_booking(bid: str, admin: dict = A):
    b = await db.bookings.find_one({"id": bid}, {"_id": 0, "idempotency_key": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    order = await db.orders.find_one({"id": b.get("order_id")}, {"_id": 0, "idempotency_key": 0}) if b.get("order_id") else None
    return {**b, "payment": order}


class AdminBookingUpdate(BaseModel):
    status: Optional[str] = None
    assigned_to: Optional[str] = None
    date: Optional[str] = None
    slot: Optional[str] = None
    admin_note: Optional[str] = None


@admin_router.patch("/bookings/{bid}")
async def admin_update_booking(bid: str, body: AdminBookingUpdate, admin: dict = A):
    b = await db.bookings.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    upd: dict[str, Any] = {}
    events = []
    if body.status and body.status != b["status"]:
        if body.status not in ("confirmed", "in_progress", "completed", "cancelled"):
            raise HTTPException(400, "Invalid status")
        if b["status"] in ("pending_payment", "expired") and body.status != "cancelled":
            raise HTTPException(400, "Unpaid bookings can only be cancelled")
        upd["status"] = body.status
        if body.status == "cancelled":
            upd.update({"cancelled_at": now_iso(), "cancelled_by": "admin"})
            if b.get("amount_paid", 0) > 0:
                upd["refund_status"] = "requested"
        if body.status == "completed":
            upd["completed_at"] = now_iso()
        events.append(f"status → {body.status}")
    if body.date and body.slot and (body.date != b["date"] or body.slot != b["slot"]):
        service = await db.services.find_one({"id": b["service_id"]}, {"_id": 0})
        if not await slot_is_free(service, body.date, body.slot):
            raise HTTPException(409, "That slot is full or unavailable")
        upd.update({"date": body.date, "slot": body.slot})
        events.append(f"rescheduled to {body.date} {body.slot}")
    if body.assigned_to is not None:
        upd["assigned_to"] = body.assigned_to.strip()
        events.append(f"assigned to {body.assigned_to.strip() or 'nobody'}")
    if body.admin_note is not None:
        upd["admin_note"] = body.admin_note
    if not upd:
        return b
    await db.bookings.update_one({"id": bid}, {"$set": upd, "$push": {"history": {"$each": [{"at": now_iso(), "event": e + " (admin)"} for e in events]}}})
    if events and any(not e.startswith("assigned") for e in events):
        msg = {"completed": "Your visit is complete. Thank you for choosing TezHelp.", "cancelled": "Your booking was cancelled by TezHelp."}.get(
            upd.get("status", ""), "; ".join(e for e in events if not e.startswith("assigned")).capitalize() + ".")
        await notify(b["user_id"], "booking_update", f"Booking {b['code']} updated", msg, f"/bookings/{bid}")
    await audit(admin, "booking_updated", "booking", bid, upd)
    return await db.bookings.find_one({"id": bid}, {"_id": 0, "idempotency_key": 0})


@admin_router.post("/bookings/{bid}/refund")
async def refund_booking(bid: str, admin: dict = A):
    b = await db.bookings.find_one({"id": bid}, {"_id": 0})
    if not b or not b.get("order_id"):
        raise HTTPException(404, "No payment on this booking")
    if b.get("refund_status") == "refunded":
        return {"ok": True, "already": True}
    order = await db.orders.find_one({"id": b["order_id"]})
    if order.get("status") != "PAID" or not order.get("razorpay_payment_id"):
        raise HTTPException(400, "Payment is not captured")
    rz = razorpay_client()
    try:
        r = await run_in_threadpool(rz.payment.refund, order["razorpay_payment_id"], {"amount": order["amount_paise"],
                                                                                       "receipt": "rf_" + b["id"][:30]})
    except Exception as e:
        raise HTTPException(502, f"Refund failed: {e}")
    await db.bookings.update_one({"id": bid}, {"$set": {"refund_status": "refunded", "refund_id": r.get("id"), "payment_status": "refunded"}})
    await db.orders.update_one({"id": order["id"]}, {"$set": {"refund_id": r.get("id"), "refunded_at": now_iso()}})
    await notify(b["user_id"], "payment", "Refund processed", f"₹{order['amount']:.2f} for {b['code']} has been refunded.", f"/bookings/{bid}")
    await audit(admin, "refund", "booking", bid)
    return {"ok": True}


# ------------------------------------------------------------------ settings
@admin_router.get("/settings")
async def settings_get(admin: dict = A):
    return await get_settings()


@admin_router.put("/settings")
async def settings_put(body: dict, admin: dict = A):
    allowed = set(DEFAULT_SETTINGS) - {"id"}
    data = {k: v for k, v in body.items() if k in allowed}
    if "slot_times" in data:
        import re as _re
        if not all(_re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in data["slot_times"]):
            raise HTTPException(400, "Slot times must look like 09:00")
        data["slot_times"] = sorted(set(data["slot_times"]))
    await db.settings.update_one({"id": "global"}, {"$set": data}, upsert=True)
    await audit(admin, "settings_updated", "settings", "global", {"keys": list(data)})
    return await get_settings()


@admin_router.get("/audit")
async def audit_logs(admin: dict = A):
    return await db.audit_logs.find({}, {"_id": 0}).sort("created_at", -1).to_list(200)


@admin_router.get("/tez")
async def tez_overview(admin: dict = A):
    return {"handoffs": await db.tez_handoffs.find({}, {"_id": 0}).sort("created_at", -1).to_list(100),
            "messages_total": await db.tez_messages.count_documents({"role": "user"}),
            "handoffs_total": await db.tez_handoffs.count_documents({}),
            "reminders_sent": await db.notifications.count_documents({"type": "tez_reminder"}),
            "members_using": len(await db.tez_messages.distinct("user_id"))}


@admin_router.post("/reminders/run")
async def reminders_run(admin: dict = A):
    return {"sent": await run_reminders()}


# ------------------------------------------------------------------ reminders
def fill(tpl: str, **kw) -> str:
    for k, v in kw.items():
        tpl = tpl.replace("{" + k + "}", str(v))
    return tpl


async def run_reminders() -> int:
    s = await get_settings()
    rules = {r["type"]: r for r in s["reminder_rules"] if r.get("enabled")}
    today = today_ist()
    sent = 0
    async for m in db.memberships.find({"status": "active"}, {"_id": 0}):
        m = await refresh_membership_status(m)
        if m["status"] != "active":
            continue
        u = await db.users.find_one({"id": m["user_id"]}, {"name": 1, "status": 1})
        if not u or u.get("status") != "active":
            continue
        mv = await membership_view(m)
        name, plan = u["name"].split()[0], m["plan_snapshot"]["name"]
        period = f"{m['id']}:{m['end_date']}"
        since = (today - date.fromisoformat(m["start_date"])).days
        upcoming = await db.bookings.find_one({"membership_id": m["id"], "status": "confirmed", "date": {"$gte": today.isoformat()}})

        async def send(rtype: str, body_kw: dict, link: str, n: int = 0):
            nonlocal sent
            r = rules[rtype]
            key = f"rem:{rtype}:{period}:{n}"
            if await db.notifications.count_documents({"dedupe": {"$regex": f"^rem:{rtype}:{period}:"}}) >= int(r.get("max_per_period", 1)):
                return
            before = await db.notifications.count_documents({"dedupe": key})
            await notify(m["user_id"], "tez_reminder", fill(r["title"], **body_kw), fill(r["body"], **body_kw), link,
                         push="push" in r.get("channels", []), dedupe=key)
            sent += int(before == 0)

        kw = {"name": name, "plan": plan, "remaining": mv["visits_remaining"], "end_date": m["end_date"]}
        if "visit_due" in rules and mv["visits_remaining"] > 0 and not upcoming and since >= int(rules["visit_due"].get("days_after_start", 7)):
            await send("visit_due", kw, "/(tabs)/book", n=since // 7)
        if "renewal" in rules and 0 <= mv["days_left"] <= int(rules["renewal"].get("days_before", 5)):
            await send("renewal", kw, "/(tabs)/membership")
        comp = m["plan_snapshot"].get("complimentary") or []
        if "complimentary" in rules and comp and since >= int(rules["complimentary"].get("days_after_start", 3)):
            await send("complimentary", {**kw, "complimentary": ", ".join(c["name"] for c in comp)}, "/(tabs)/tez")
    if "upcoming_booking" in rules:
        r = rules["upcoming_booking"]
        horizon = now() + timedelta(hours=int(r.get("hours_before", 24)))
        async for b in db.bookings.find({"status": "confirmed", "date": {"$gte": today.isoformat(), "$lte": (today + timedelta(days=2)).isoformat()}}, {"_id": 0}):
            if now() <= slot_datetime(b["date"], b["slot"]) <= horizon:
                key = f"rem:upcoming:{b['id']}:{b['date']}{b['slot']}"
                if not await db.notifications.find_one({"dedupe": key}):
                    u = await db.users.find_one({"id": b["user_id"]}, {"name": 1})
                    await notify(b["user_id"], "booking_reminder", r["title"],
                                 fill(r["body"], name=(u or {}).get("name", "").split(" ")[0], service=b["service_name"], date=b["date"], slot=b["slot"]),
                                 f"/bookings/{b['id']}", push="push" in r.get("channels", []), dedupe=key)
                    sent += 1
    return sent


# ------------------------------------------------------------------ CSV import
CSV_FIELDS = ["name", "mobile", "email", "household_name", "flat", "society", "address", "locality", "city", "pincode",
              "access_instructions", "bathrooms", "plan_name", "membership_start", "visits_used"]
SAMPLE = ("name,mobile,email,household_name,flat,society,address,locality,city,pincode,access_instructions,bathrooms,plan_name,membership_start,visits_used\n"
          "Asha Mehta,9876500001,asha@example.com,Home,B-1204,DLF The Crest,Sector 54 Road,Sector 54,Gurugram,122011,Ask guard to call,2,TezHelp Membership,2026-11-01,0\n"
          "Rohit Verma,9876500002,,Home,A-301,M3M Golf Estate,,Sector 65,Gurugram,122102,,1,,,\n")


@admin_router.get("/csv/sample", response_class=PlainTextResponse)
async def csv_sample():
    return PlainTextResponse(SAMPLE, headers={"Content-Disposition": "attachment; filename=tez_customers_sample.csv"})


class CsvIn(BaseModel):
    csv_text: str
    mapping: dict[str, str] = {}
    send_invites: bool = False
    file_name: str = "upload.csv"


def parse_csv(body: CsvIn) -> tuple[list[str], list[dict]]:
    if len(body.csv_text) > 2_000_000:
        raise HTTPException(400, "File too large (max 2 MB)")
    reader = csv.DictReader(io.StringIO(body.csv_text.lstrip("\ufeff")))
    headers = [h.strip() for h in (reader.fieldnames or [])]
    if not headers:
        raise HTTPException(400, "The file has no header row")
    mapping = {f: body.mapping.get(f) or (f if f in headers else "") for f in CSV_FIELDS}
    rows = []
    for raw in reader:
        raw = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
        rows.append({f: raw.get(h, "") if h else "" for f, h in mapping.items()})
    return headers, rows


async def validate_rows(rows: list[dict]) -> list[dict]:
    plans = {p["name"].lower(): p async for p in db.plans.find({}, {"_id": 0})}
    seen = set()
    out = []
    for i, r in enumerate(rows, start=2):
        errors, actions = [], []
        mobile = None
        if not r["name"]:
            errors.append("name is required")
        try:
            mobile = normalize_mobile(r["mobile"])
        except HTTPException as e:
            errors.append(f"mobile: {e.detail}")
        if mobile and mobile in seen:
            errors.append("duplicate mobile in this file")
        seen.add(mobile)
        existing = await db.users.find_one({"mobile": mobile}, {"id": 1}) if mobile else None
        actions.append("update customer" if existing else "create customer")
        has_hh = any(r[k] for k in ("flat", "society", "locality"))
        if has_hh:
            if not (r["flat"] and r["society"] and r["locality"]):
                errors.append("household needs flat, society and locality")
            elif existing and await db.households.find_one({"user_id": existing["id"], "flat": r["flat"], "society": r["society"]}):
                actions.append("household exists (skip)")
            else:
                actions.append("create household")
        if r["bathrooms"] and not r["bathrooms"].isdigit():
            errors.append("bathrooms must be a number")
        if r["plan_name"]:
            if r["plan_name"].lower() not in plans:
                errors.append(f"unknown plan '{r['plan_name']}'")
            elif not has_hh:
                errors.append("membership needs a household")
            else:
                if r["membership_start"]:
                    try:
                        date.fromisoformat(r["membership_start"])
                    except ValueError:
                        errors.append("membership_start must be YYYY-MM-DD")
                if existing and await db.memberships.find_one({"user_id": existing["id"], "status": {"$in": ["active", "paused"]}}):
                    actions.append("membership exists (skip)")
                else:
                    actions.append("create membership")
        if r["visits_used"] and not r["visits_used"].isdigit():
            errors.append("visits_used must be a number")
        out.append({"row": i, "data": {**r, "mobile": mobile or r["mobile"]}, "errors": errors, "actions": actions,
                    "status": "error" if errors else "ok"})
    return out


@admin_router.post("/csv/preview")
async def csv_preview(body: CsvIn, admin: dict = A):
    headers, rows = parse_csv(body)
    checked = await validate_rows(rows)
    return {"headers": headers, "fields": CSV_FIELDS, "rows": checked[:500], "total": len(checked),
            "valid": sum(1 for r in checked if r["status"] == "ok"), "invalid": sum(1 for r in checked if r["status"] == "error")}


@admin_router.post("/csv/import")
async def csv_import(body: CsvIn, admin: dict = A):
    _, rows = parse_csv(body)
    checked = await validate_rows(rows)
    plans = {p["name"].lower(): p async for p in db.plans.find({}, {"_id": 0})}
    summary = {"customers_created": 0, "customers_updated": 0, "households_created": 0, "memberships_created": 0,
               "skipped": 0, "errors": [], "invites": []}
    for r in checked:
        if r["errors"]:
            summary["skipped"] += 1
            summary["errors"].append({"row": r["row"], "errors": r["errors"]})
            continue
        d = r["data"]
        try:
            u = await db.users.find_one({"mobile": d["mobile"]})
            if u:
                upd = {"name": d["name"]} | ({"email": d["email"]} if d["email"] else {})
                await db.users.update_one({"id": u["id"]}, {"$set": upd})
                summary["customers_updated"] += 1
            else:
                u = {"id": uid(), "name": d["name"], "mobile": d["mobile"], "email": d["email"] or None, "pin_hash": None,
                     "role": "customer", "status": "pending_activation", "source": "csv", "notif_prefs": {}, "session_version": 0,
                     "created_at": now_iso()}
                await db.users.insert_one(u)
                summary["customers_created"] += 1
                if body.send_invites:
                    summary["invites"].append(await invite_customer(u["id"], admin))
            hh = None
            if d["flat"] and d["society"]:
                hh = await db.households.find_one({"user_id": u["id"], "flat": d["flat"], "society": d["society"]})
                if not hh:
                    hh = {"id": uid(), "user_id": u["id"], "name": d["household_name"] or "Home", "flat": d["flat"], "society": d["society"],
                          "address": d["address"], "locality": d["locality"], "city": d["city"] or "Gurugram", "pincode": d["pincode"],
                          "access_instructions": d["access_instructions"], "bathrooms": int(d["bathrooms"] or 1), "preferences": "",
                          "created_at": now_iso()}
                    await db.households.insert_one(hh)
                    summary["households_created"] += 1
            if d["plan_name"] and hh and "create membership" in r["actions"]:
                await create_admin_membership(admin, AdminMembershipIn(user_id=u["id"], household_id=hh["id"],
                                                                       plan_id=plans[d["plan_name"].lower()]["id"],
                                                                       start_date=d["membership_start"] or None,
                                                                       visits_used=int(d["visits_used"] or 0)), "csv")
                summary["memberships_created"] += 1
        except HTTPException as e:
            summary["skipped"] += 1
            summary["errors"].append({"row": r["row"], "errors": [str(e.detail)]})
    log = {"id": uid(), "file_name": body.file_name, "admin_id": admin["id"], "admin_name": admin["name"], "rows": len(checked),
           **{k: v for k, v in summary.items() if k != "invites"}, "created_at": now_iso()}
    await db.import_logs.insert_one(dict(log))
    await audit(admin, "csv_import", "import", log["id"], {k: v for k, v in summary.items() if isinstance(v, int)})
    return summary


@admin_router.get("/imports")
async def imports(admin: dict = A):
    return await db.import_logs.find({}, {"_id": 0}).sort("created_at", -1).to_list(50)
