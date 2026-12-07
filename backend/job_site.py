"""On-site extra work for TezHelp's own partners.

Flow: the partner (at the customer's home, after arriving) asks for extra work -> items from the catalogue (a service or add-on) go straight to the
customer; anything custom goes to an admin first -> the customer approves and pays in the app -> the lines are added to the booking.
Nothing is ever charged without the customer's approval, and a partner can't finish a job while an extra is still waiting.
"""
from typing import List, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only
    from backend.site_otp import regenerate
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only
    from site_otp import regenerate

site_router = APIRouter(prefix="/api")
MAX_CUSTOM_PRICE = 5000.0      # ex-GST per unit; above this the team should quote it
CUSTOM_GST = 18.0
OPEN = ("pending_admin", "pending_customer")
MAX_OPEN = 3


class ExtraItemIn(BaseModel):
    kind: Literal["service", "addon", "custom"]
    ref_id: str = ""
    qty: int = Field(default=1, ge=1, le=20)
    name: str = Field(default="", max_length=80)
    price: float = Field(default=0, ge=0, le=MAX_CUSTOM_PRICE)


class ExtraIn(BaseModel):
    items: List[ExtraItemIn] = Field(min_length=1, max_length=6)
    note: str = Field(default="", max_length=300)


async def _job(bid: str, user: dict) -> dict:
    b = await db.bookings.find_one({"id": bid, "assigned_to": user["id"]}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Job not found")
    return b


async def build_lines(b: dict, items: List[ExtraItemIn]) -> tuple[list, bool]:
    m = await active_membership(b["user_id"])
    member = bool(m and m["status"] == "active")
    lines, custom = [], False
    for it in items:
        if it.kind == "service":
            s = await db.services.find_one({"id": it.ref_id, "active": True}, {"_id": 0})
            if not s:
                raise HTTPException(400, "That service is not available")
            lo, hi = int(s.get("min_units") or 1), int(s.get("max_units") or 10)
            if not lo <= it.qty <= hi:
                raise HTTPException(400, f"Choose between {lo} and {hi} {s.get('unit_label') or 'units'} for {s['name']}")
            price = float(s["member_price"]) if member and s.get("member_price") else float(s["price"])
            lines.append(line(f"{s['name']} · {it.qty} {str(s.get('unit_label') or 'unit').removeprefix('per ')}(s)", price, it.qty, s.get("gst_rate", 18), "extra_service", False, s["id"]))
        elif it.kind == "addon":
            a = await db.addons.find_one({"id": it.ref_id, "active": True}, {"_id": 0})
            if not a or (a.get("member_only") and not member):
                raise HTTPException(400, "That add-on is not available")
            if it.qty > int(a.get("max_qty") or 1):
                raise HTTPException(400, f"Maximum quantity for {a['name']} is {a.get('max_qty') or 1}")
            lines.append(line(a["name"], float(a["price"]), it.qty, a.get("gst_rate", 18), "extra_addon", False, a["id"]))
        else:
            name = it.name.strip()
            if len(name) < 3 or it.price <= 0:
                raise HTTPException(400, "Describe the extra work and give its price")
            custom = True
            lines.append(line(name, it.price, it.qty, CUSTOM_GST, "extra_custom", False, ""))
    return lines, custom


def money_str(x: float) -> str:
    return f"₹{x:,.0f}" if float(x).is_integer() else f"₹{x:,.2f}"


def _tot(lines: list) -> dict:
    return totals(lines)


async def _admins() -> list:
    return [a["id"] async for a in db.users.find({"role": "admin", "status": "active"}, {"id": 1}).limit(20)]


# ------------------------------------------------------------------ partner side
@site_router.get("/partner/jobs/{bid}/extras/catalogue")
async def extras_catalogue(bid: str, user: dict = Depends(partner_only)):
    b = await _job(bid, user)
    m = await active_membership(b["user_id"])
    member = bool(m and m["status"] == "active")
    svc = [{"id": s["id"], "name": s["name"], "unit_label": str(s.get("unit_label") or "unit").removeprefix("per "), "min_units": int(s.get("min_units") or 1),
            "max_units": int(s.get("max_units") or 10), "price": float(s["member_price"]) if member and s.get("member_price") else float(s["price"])}
           async for s in db.services.find({"active": True, "coming_soon": {"$ne": True}}, {"_id": 0}).sort("sort", 1)]
    add = [{"id": a["id"], "name": a["name"], "price": float(a["price"]), "max_qty": int(a.get("max_qty") or 1)}
           async for a in db.addons.find({"active": True}, {"_id": 0}).sort("sort", 1) if not (a.get("member_only") and not member)]
    return {"services": svc, "addons": add, "max_custom_price": MAX_CUSTOM_PRICE}


@site_router.post("/partner/jobs/{bid}/extras")
async def request_extra(bid: str, body: ExtraIn, user: dict = Depends(partner_only)):
    b = await _job(bid, user)
    if b["status"] not in ("confirmed", "in_progress") or (b.get("progress") or "assigned") not in ("arrived", "started"):
        raise HTTPException(400, "You can add extra work once you've reached the customer's home and until the job is finished")
    if await db.booking_extras.count_documents({"booking_id": bid, "status": {"$in": list(OPEN)}}) >= MAX_OPEN:
        raise HTTPException(400, "Finish the extra requests that are already waiting first")
    lines, custom = await build_lines(b, body.items)
    t = _tot(lines)
    x = {"id": uid(), "booking_id": bid, "code": b["code"], "service_name": b["service_name"], "user_id": b["user_id"], "partner_id": user["id"], "partner_name": user["name"],
         "lines": t["lines"], "subtotal": t["subtotal"], "gst": t["gst"], "total": t["total"], "note": body.note.strip(), "custom": custom,
         "status": "pending_admin" if custom else "pending_customer", "created_at": now_iso(),
         "history": [{"at": now_iso(), "event": f"requested by {user['name']}"}]}
    await db.booking_extras.insert_one(dict(x))
    summary = ", ".join(l["name"] for l in x["lines"])[:100]
    if custom:
        for a in await _admins():
            await notify(a, "booking_update", "Extra work needs your OK", f"{b['code']}: {summary} ({money_str(x['total'])}). The customer sees it once you approve.", "/admin")
    else:
        await notify(b["user_id"], "booking_update", "Extra work needs your approval", f"{user['name'].split(' ')[0]} suggests: {summary} ({money_str(x['total'])}). Approve it in the app to go ahead.", f"/bookings/{bid}", must_see=True)
    await audit(user, "extra_requested", "booking", bid, {"extra": x["id"], "total": x["total"], "custom": custom})
    return x


@site_router.post("/partner/jobs/{bid}/extras/{xid}/cancel")
async def partner_cancel_extra(bid: str, xid: str, user: dict = Depends(partner_only)):
    await _job(bid, user)
    res = await db.booking_extras.update_one({"id": xid, "booking_id": bid, "partner_id": user["id"], "status": {"$in": list(OPEN)}},
                                             {"$set": {"status": "cancelled", "closed_at": now_iso()}, "$push": {"history": {"at": now_iso(), "event": "cancelled by partner"}}})
    if not res.modified_count:
        raise HTTPException(409, "This request is already closed")
    return {"ok": True}


# ------------------------------------------------------------------ customer side
@site_router.get("/bookings/{bid}/extras")
async def customer_extras(bid: str, user: dict = Depends(current_user)):
    if not await db.bookings.find_one({"id": bid, "user_id": user["id"]}, {"id": 1}):
        raise HTTPException(404, "Booking not found")
    return await db.booking_extras.find({"booking_id": bid, "status": {"$ne": "pending_admin"}}, {"_id": 0}).sort("created_at", 1).to_list(50)


@site_router.post("/bookings/{bid}/extras/{xid}/approve")
async def customer_approve_extra(bid: str, xid: str, user: dict = Depends(current_user)):
    try:
        from backend.server import checkout_payload, create_order
    except ModuleNotFoundError:
        from server import checkout_payload, create_order
    x = await db.booking_extras.find_one({"id": xid, "booking_id": bid, "user_id": user["id"]}, {"_id": 0})
    if not x:
        raise HTTPException(404, "Request not found")
    if x["status"] != "pending_customer":
        raise HTTPException(409, "This request is no longer waiting for you")
    b = await db.bookings.find_one({"id": bid}, {"_id": 0, "status": 1})
    if not b or b["status"] not in ("confirmed", "in_progress"):
        raise HTTPException(409, "This visit is no longer open")
    order = await create_order(user, "booking_extra", xid, x["total"], f"extra:{xid}", f"Extra work · {x['code']}")
    await db.booking_extras.update_one({"id": xid}, {"$set": {"order_id": order["id"], "approved_at": now_iso()}, "$push": {"history": {"at": now_iso(), "event": "customer approved, payment started"}}})
    return {"payment": checkout_payload(order, user), "extra": x}


class DeclineIn(BaseModel):
    reason: str = Field(default="", max_length=200)


@site_router.post("/bookings/{bid}/extras/{xid}/decline")
async def customer_decline_extra(bid: str, xid: str, body: DeclineIn, user: dict = Depends(current_user)):
    x = await db.booking_extras.find_one({"id": xid, "booking_id": bid, "user_id": user["id"]}, {"_id": 0})
    if not x:
        raise HTTPException(404, "Request not found")
    res = await db.booking_extras.update_one({"id": xid, "status": "pending_customer"}, {"$set": {"status": "declined", "closed_at": now_iso(), "decline_reason": body.reason.strip()},
                                                                                         "$push": {"history": {"at": now_iso(), "event": "declined by customer"}}})
    if not res.modified_count:
        raise HTTPException(409, "This request is no longer waiting for you")
    await notify(x["partner_id"], "booking_update", "Customer declined the extra work", f"{x['code']}: please carry on with the booked service.", "/partner")
    return {"ok": True}


@site_router.post("/bookings/{bid}/start-code/new")
async def new_start_code(bid: str, user: dict = Depends(current_user)):
    b = await db.bookings.find_one({"id": bid, "user_id": user["id"]}, {"_id": 0})
    if not b or b["status"] != "confirmed":
        raise HTTPException(404, "Booking not found")
    await regenerate(b)
    return {"ok": True}


async def apply_extra_order(order: dict) -> dict:
    """After a VERIFIED payment: add the approved lines to the booking. Idempotent: the status flip claims it once."""
    x = await db.booking_extras.find_one({"id": order["ref_id"], "user_id": order["user_id"]}, {"_id": 0})
    if not x:
        raise HTTPException(404, "Extra work not found")
    res = await db.booking_extras.update_one({"id": x["id"], "status": {"$in": ["pending_customer", "declined", "cancelled"]}},
                                             {"$set": {"status": "paid", "paid_at": now_iso(), "amount_paid": order["amount"]}, "$push": {"history": {"at": now_iso(), "event": "paid"}}})
    if res.modified_count:
        await db.bookings.update_one({"id": x["booking_id"]}, {"$push": {"lines": {"$each": x["lines"]}, "history": {"at": now_iso(), "event": f"extra work added and paid: {money_str(x['total'])}"}},
                                                               "$inc": {"subtotal": x["subtotal"], "gst": x["gst"], "total": x["total"], "amount_paid": x["total"], "extras_total": x["total"]}})
        await notify(x["partner_id"], "booking_update", "Extra work approved and paid", f"{x['code']}: the customer paid {money_str(x['total'])}. You can go ahead.", "/partner")
    return {"extra": await db.booking_extras.find_one({"id": x["id"]}, {"_id": 0}), "booking_id": x["booking_id"]}


# ------------------------------------------------------------------ admin side
@site_router.get("/admin/bookings/{bid}/extras")
async def admin_extras(bid: str, admin: dict = Depends(admin_only)):
    return await db.booking_extras.find({"booking_id": bid}, {"_id": 0}).sort("created_at", 1).to_list(50)


class DecisionIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=200)


@site_router.post("/admin/booking-extras/{xid}/decision")
async def admin_decide_extra(xid: str, body: DecisionIn, admin: dict = Depends(admin_only)):
    x = await db.booking_extras.find_one({"id": xid}, {"_id": 0})
    if not x:
        raise HTTPException(404, "Request not found")
    new = "pending_customer" if body.approve else "rejected"
    res = await db.booking_extras.update_one({"id": xid, "status": "pending_admin"}, {"$set": {"status": new, "decided_by": admin["id"], "decided_at": now_iso(), "admin_note": body.note.strip()},
                                                                                       "$push": {"history": {"at": now_iso(), "event": f"{'approved' if body.approve else 'rejected'} by admin"}}})
    if not res.modified_count:
        raise HTTPException(409, "This request has already been handled")
    if body.approve:
        await notify(x["user_id"], "booking_update", "Extra work needs your approval", f"{x['partner_name'].split(' ')[0]} suggests: {', '.join(l['name'] for l in x['lines'])[:100]} ({money_str(x['total'])}). Approve it in the app to go ahead.", f"/bookings/{x['booking_id']}", must_see=True)
    else:
        await notify(x["partner_id"], "booking_update", "Extra work was not approved", f"{x['code']}: {body.note.strip() or 'Please carry on with the booked service.'}", "/partner")
    await audit(admin, "extra_decided", "booking", x["booking_id"], {"extra": xid, "approve": body.approve})
    return await db.booking_extras.find_one({"id": xid}, {"_id": 0})
