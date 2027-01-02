"""TezHelp laundry admin: live ops, orders, dispatch, Pros, customers, areas, claims, money, prices. Prefix /api/laundry/admin. Every change is written to the audit log."""
import asyncio
import re
from urllib.parse import quote_plus
from starlette.concurrency import run_in_threadpool
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
    from backend import ld_dispatch as D
    from backend.ld_orders import cancel_order, clear_due, order_view, _clean
    from backend.ld_reports import order_money
    from backend.ld_pro import UPI_RE
    from backend.partners import admin_only
    from backend.uploads import get_object, StorageError
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C
    import ld_dispatch as D
    from ld_orders import cancel_order, clear_due, order_view, _clean
    from ld_reports import order_money
    from ld_pro import UPI_RE
    from partners import admin_only
    from uploads import get_object, StorageError

admin_router = APIRouter(prefix="/api/laundry/admin")
LOOP_SECONDS = 30


# ---------------------------------------------------------------- live ops
@admin_router.get("/overview")
async def overview(admin: dict = Depends(admin_only)):
    db = C._db()
    t = now()
    day0 = iso(at_ist(ist(t).date(), "00:00"))
    orders_today = await db.ld_orders.count_documents({"created_at": {"$gte": day0}})
    active = [_clean(o) async for o in db.ld_orders.find({"status": {"$in": list(ACTIVE_STATUSES)}}, {"_id": 0}).sort("pickup_at", 1).limit(300)]
    for o in active:
        o["late_risk"] = parse(o["deliver_by"]) - t < timedelta(hours=2) and o["status"] in ("booked", "assigned", "picked_up", "washing")
    deliv = await db.ld_orders.count_documents({"delivered_at": {"$gte": day0}})
    late = await db.ld_orders.count_documents({"delivered_at": {"$gte": day0}, "late": True})
    alerts = [a async for a in db.ld_alerts.find({"open": True}, {"_id": 0}).sort("at", -1).limit(50)]
    revenue = 0
    async for e in db.ld_ledger.find({"account": "revenue", "kind": "delivery", "at": {"$gte": day0}}, {"_id": 0, "credit": 1}):
        revenue += e["credit"]
    return {"kpis": {"orders_today": orders_today, "active": len(active), "unassigned": sum(1 for o in active if o["status"] == "booked" and parse(o["pickup_at"]) - t <= timedelta(hours=24)), "scheduled": sum(1 for o in active if o["status"] == "booked" and parse(o["pickup_at"]) - t > timedelta(hours=24)), "delivered_today": deliv, "late_risk": sum(1 for o in active if o["late_risk"]),
                     "pros_online": await db.ld_pros.count_documents({"status": "active", "online": True}), "pros_pending": await db.ld_pros.count_documents({"status": "applied"}),
                     "open_claims": await db.ld_claims.count_documents({"status": "open"}), "revenue_today": revenue}, "alerts": alerts, "orders": active}


class GstPaidIn(BaseModel):
    amount: int = Field(ge=100, le=100_000_000)               # paise
    note: str = Field(default="", max_length=200)


@admin_router.post("/gst-payments")
async def gst_payment(body: GstPaidIn, admin: dict = Depends(admin_only)):
    """Record GST paid to the government, so "GST still to pay" goes down. The money leaves the bank: gst_payable down, gateway (cash) out."""
    due = await C.balance("gst_payable")
    if body.amount > due:
        raise HTTPException(400, f"That is more than the GST still to pay (Rs {due // 100})")
    pid = uid()
    await C.post("gst_payment", pid, [("gst_payable", body.amount, 0), ("gateway", 0, body.amount)])
    await C._db().ld_gst_payments.insert_one({"id": pid, "at": iso(now()), "amount": body.amount, "note": body.note.strip(), "by": admin["id"]})
    await audit(admin, "gst_payment", "ld_gst_payment", pid, {"amount": body.amount})
    return {"ok": True, "to_pay": due - body.amount}


# What the admin needs to notice, newest first. The dashboard asks for this every 3 seconds, so it is a handful of small, limited queries.
URGENT_ALERTS = ("sos", "unaccepted", "payment_failed", "claim", "late_risk")


@admin_router.get("/notifications")
async def notifications(admin: dict = Depends(admin_only)):
    """`counts`: things waiting for the admin right now. `items`: recent events (bookings, cancellations, Pro applications, payout requests, alerts), newest first.
    The screen keeps what the admin has already read and shows the rest as new."""
    db = C._db()
    t = now()
    since = iso(t - timedelta(hours=48))
    items = []
    async for o in db.ld_orders.find({"created_at": {"$gte": since}}, {"_id": 0}).sort("created_at", -1).limit(30):
        items.append({"id": f"booking:{o['id']}", "kind": "booking", "level": "info", "title": f"New booking {o['no']}", "at": o["created_at"], "section": "orders", "order_id": o["id"],
                      "text": f"{o.get('customer_name', '')} · {C.qty_of(o, o['est_grams'])} · Rs {(o.get('paid') or (o.get('quote') or {}).get('payable') or 0) // 100} · pickup {(o.get('slot') or {}).get('label', '')} · {o.get('pincode', '')}"})
    async for o in db.ld_orders.find({"status": "cancelled", "updated_at": {"$gte": since}}, {"_id": 0}).sort("updated_at", -1).limit(15):
        items.append({"id": f"cancel:{o['id']}", "kind": "cancelled", "level": "attention", "title": f"Order {o['no']} cancelled", "at": o["updated_at"], "section": "orders", "order_id": o["id"],
                      "text": f"{o.get('customer_name', '')} · {o.get('pincode', '')}"})
    async for pr in db.ld_pros.find({"status": "applied"}, {"_id": 0}).sort("created_at", -1).limit(20):
        items.append({"id": f"pro:{pr['id']}", "kind": "pro", "level": "attention", "title": "New Laundry Pro application", "at": pr["created_at"], "section": "pros", "order_id": "",
                      "text": f"{pr['name']} · {pr.get('mobile', '')} · {pr.get('pincode', '')} · waiting for your approval"})
    reqs = [r async for r in db.ld_payouts.find({"status": "requested"}, {"_id": 0}).sort("requested_at", -1).limit(20)]
    names = await _pro_names({r["pro_id"] for r in reqs}) if reqs else {}
    for r in reqs:
        items.append({"id": f"payout:{r['id']}", "kind": "payout", "level": "attention", "title": f"Payout request: Rs {r['amount'] // 100}", "at": r.get("requested_at") or iso(t), "section": "money", "order_id": "",
                      "text": f"{names.get(r['pro_id'], {}).get('name', 'A Pro')} asked for Rs {r['amount'] // 100} to {r.get('upi', '')}"})
    async for a in db.ld_alerts.find({"open": True}, {"_id": 0}).sort("at", -1).limit(30):
        items.append({"id": f"alert:{a['id']}", "kind": a["kind"], "level": "urgent" if a["kind"] in URGENT_ALERTS else "attention", "title": {"unaccepted": "Nobody has accepted an order", "sos": "SOS from a Pro", "claim": "Customer reported a problem",
                      "late_risk": "Order at risk of being late", "low_rating": "Low rating", "heavy_weight": "Weight much higher than booked", "payment_failed": "Payment failed", "pro_offline": "Pro went offline"}.get(a["kind"], "Alert"),
                      "at": a["at"], "section": "ops", "order_id": a.get("order_id") or "", "text": a["text"]})
    items.sort(key=lambda i: i["at"], reverse=True)
    return {"now": iso(t), "items": items[:60],
            "counts": {"unassigned": await db.ld_orders.count_documents({"status": "booked"}), "pros_pending": await db.ld_pros.count_documents({"status": "applied"}), "payout_requests": await db.ld_payouts.count_documents({"status": "requested"}),
                       "payout_amount": sum(r["amount"] for r in reqs), "open_alerts": await db.ld_alerts.count_documents({"open": True}), "open_claims": await db.ld_claims.count_documents({"status": "open"})}}


@admin_router.post("/alerts/{aid}/close")
async def close_alert(aid: str, admin: dict = Depends(admin_only)):
    await C._db().ld_alerts.update_one({"id": aid}, {"$set": {"open": False, "closed_by": admin["id"], "closed_at": iso(now())}})
    await audit(admin, "close_alert", "ld_alert", aid)
    return {"ok": True}


# ---------------------------------------------------------------- orders
@admin_router.get("/orders")
async def orders(status: str = "", q: str = "", admin: dict = Depends(admin_only)):
    f = {}
    if status:
        f["status"] = status
    if q.strip():
        f["$or"] = [{"no": {"$regex": q.strip(), "$options": "i"}}, {"customer_mobile": {"$regex": q.strip()}}]
    return [{**_clean(o), "money": order_money(o)} async for o in C._db().ld_orders.find(f, {"_id": 0}).sort("created_at", -1).limit(200)]


@admin_router.get("/orders-summary")
async def orders_summary(admin: dict = Depends(admin_only)):
    """The booking picture at a glance: how many orders are in each stage, and what was booked today."""
    db = C._db()
    t = now()
    day0 = iso(at_ist(ist(t).date(), "00:00"))
    counts: dict = {}
    value = 0
    today = 0
    async for o in db.ld_orders.find({}, {"_id": 0, "status": 1, "created_at": 1, "quote": 1, "final": 1, "pro_earning": 1, "pickup_at": 1}):
        counts[o["status"]] = counts.get(o["status"], 0) + 1
        if o["created_at"] >= day0 and o["status"] != "cancelled":
            today += 1
            value += order_money(o)["sale"]
    waiting = await db.ld_orders.count_documents({"status": "booked", "pickup_at": {"$lte": iso(t + timedelta(hours=24))}})
    scheduled = await db.ld_orders.count_documents({"status": "booked", "pickup_at": {"$gt": iso(t + timedelta(hours=24))}})
    return {"counts": counts, "booked_today": today, "sale_today": value, "waiting": waiting, "scheduled": scheduled,
            "in_progress": sum(counts.get(s, 0) for s in ("assigned", "picked_up", "washing", "ready", "out_for_delivery"))}


@admin_router.get("/orders/{oid}")
async def order(oid: str, admin: dict = Depends(admin_only)):
    o = await C._db().ld_orders.find_one({"id": oid}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Order not found")
    v = await order_view(o)
    v["offers"] = [x async for x in C._db().ld_offers.find({"order_id": oid}, {"_id": 0})]
    v["customer_mobile"] = o["customer_mobile"]
    v["review_asked_at"] = o.get("review_asked_at")
    v["review_wa"] = review_message(o, (await C.get_config()).get("reviews") or {}).get("url", "")
    v["money"] = order_money(o)
    return v


class AssignIn(BaseModel):
    pro_id: str


def review_message(o: dict, rv: dict) -> dict:
    """The WhatsApp message asking a customer to rate TezHelp on Google and follow on social media, and the wa.me link that opens it. {} while there is nothing to send."""
    digits = "".join(ch for ch in str(o.get("customer_mobile", "")) if ch.isdigit())
    if o["status"] not in ("delivered", "closed") or len(digits) < 10 or not any(rv.get(k) for k in ("google_url", "instagram_url", "facebook_url", "youtube_url")):
        return {}
    first = (o.get("customer_name") or "").strip().split(" ")[0] or "there"
    lines = [f"Hi {first}, thank you for choosing TezHelp! Your order {o['no']} has been delivered."]
    if rv.get("google_url"):
        lines += ["", "If you liked our service, please take a minute to rate us on Google. It helps a small local team a lot:", rv["google_url"]]
    social = [(lbl, rv[k]) for lbl, k in (("Instagram", "instagram_url"), ("Facebook", "facebook_url"), ("YouTube", "youtube_url")) if rv.get(k)]
    if social:
        lines += ["", "Follow us for offers and laundry tips:"] + [f"{lbl}: {u}" for lbl, u in social]
    lines += ["", "See you at your next pickup!"]
    text = "\n".join(lines)
    return {"url": f"https://wa.me/{digits}?text={quote_plus(text)}", "text": text}


@admin_router.post("/orders/{oid}/review-request")
async def review_request(oid: str, admin: dict = Depends(admin_only)):
    """Records that the admin opened the review message for this order (the message itself is sent from their own WhatsApp), so it is not sent twice by accident."""
    db = C._db()
    o = await db.ld_orders.find_one({"id": oid}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Order not found")
    if o["status"] not in ("delivered", "closed"):
        raise HTTPException(409, "Ask for a review after the order is delivered")
    if not review_message(o, (await C.get_config()).get("reviews") or {}):
        raise HTTPException(400, "Add your Google review link in Settings, Reviews & social, first")
    now_ = iso(now())
    await db.ld_orders.update_one({"id": oid}, {"$set": {"review_asked_at": now_}})
    await audit(admin, "review_request", "ld_order", oid, {"mobile": o.get("customer_mobile")})
    return {"sent_at": now_}


@admin_router.post("/orders/{oid}/assign")
async def assign(oid: str, body: AssignIn, admin: dict = Depends(admin_only)):
    db = C._db()
    o = await db.ld_orders.find_one({"id": oid}, {"_id": 0})
    p = await db.ld_pros.find_one({"id": body.pro_id, "status": "active"}, {"_id": 0})
    if not o or not p:
        raise HTTPException(404, "Order or Pro not found")
    cfg = await get_config()
    if p.get("pincode") != o.get("pincode") and o.get("source") != "pilot":  # pilot leads: admin may pick any Pro
        raise HTTPException(400, f"{p['name']} works pincode {p.get('pincode')}, but this order is in {o.get('pincode')}")
    if o["status"] == "assigned":
        o = await move(o, "booked", admin, "Reassigned", {"pro_id": None})
    await db.ld_offers.update_many({"order_id": oid, "status": "pending"}, {"$set": {"status": "expired"}})
    earn = C.est_earning(cfg, o)
    await move(o, "assigned", admin, f"Assigned to {p['name']}", {"pro_id": p["id"], "pro_earning": earn, "assigned_at": iso(now())})
    await notify(p["user_id"], "booking_update", "A job was assigned to you", f"{o['no']} - you earn Rs {earn // 100}.", "/pro", must_see=True)
    await audit(admin, "assign", "ld_order", oid, {"pro": p["id"]})
    return await order(oid, admin)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=300)


@admin_router.post("/orders/{oid}/cancel")
async def cancel(oid: str, body: NoteIn, admin: dict = Depends(admin_only)):
    o = await C._db().ld_orders.find_one({"id": oid}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Order not found")
    await cancel_order(o, admin, body.note or "Cancelled by TezHelp")
    await audit(admin, "cancel", "ld_order", oid, {"note": body.note})
    return await order(oid, admin)


class MoneyIn(BaseModel):
    amount: int = Field(ge=100, le=1000000)
    note: str = Field(default="", max_length=200)


@admin_router.post("/orders/{oid}/credit")
async def credit(oid: str, body: MoneyIn, admin: dict = Depends(admin_only)):
    o = await C._db().ld_orders.find_one({"id": oid}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Order not found")
    await C.post("goodwill", oid, [("marketing", body.amount, 0), (f"cust_credit:{o['customer_id']}", 0, body.amount)])
    await C.event(oid, "credit", admin, f"Credit Rs {body.amount // 100}: {body.note}")
    await notify(o["customer_id"], "booking_update", "Credit added", f"Rs {body.amount // 100} added to your TezHelp credits.", f"/orders/{oid}")
    await audit(admin, "credit", "ld_order", oid, {"amount": body.amount})
    return {"ok": True}


@admin_router.post("/orders/{oid}/waive-due")
async def waive_due(oid: str, admin: dict = Depends(admin_only)):
    """The customer cannot or will not pay the extra for a heavier load: TezHelp absorbs it (shown as a cost) so the Pro can deliver."""
    o = await C._db().ld_orders.find_one_and_update({"id": oid, "balance_due": {"$gt": 0}}, {"$set": {"balance_due": 0}})
    if not o:
        raise HTTPException(409, "No extra is waiting to be paid on this order")
    await clear_due(o, o["balance_due"], "waived")
    await audit(admin, "waive_due", "ld_order", oid, {"amount": o["balance_due"]})
    return {"ok": True}


@admin_router.post("/orders/{oid}/refund")
async def refund(oid: str, body: MoneyIn, admin: dict = Depends(admin_only)):
    o = await C._db().ld_orders.find_one({"id": oid}, {"_id": 0})
    if not o or o["status"] not in ("delivered", "closed", "claim_open"):
        raise HTTPException(409, "Only a delivered order can be refunded")
    paid = (o.get("final") or o["quote"])["payable"] + o.get("tip", 0)
    if body.amount > paid:
        raise HTTPException(400, f"Refund can be at most Rs {paid // 100}")
    await C.post("refund", oid, [("revenue", body.amount, 0), (f"cust_credit:{o['customer_id']}", 0, body.amount)])      # refunds go to the customer's wallet
    await notify(o["customer_id"], "booking_update", "Refund in your wallet", f"Rs {body.amount // 100} refunded to your TezHelp wallet for {o['no']}.", f"/orders/{oid}")
    await C.event(oid, "refund", admin, f"Refund Rs {body.amount // 100}: {body.note}")
    await audit(admin, "refund", "ld_order", oid, {"amount": body.amount})
    return {"ok": True}


@admin_router.get("/orders/{oid}/candidates")
async def candidates(oid: str, admin: dict = Depends(admin_only)):
    """Approved Pros in the order's pincode, best first. `available` says whether she could take it right now, and `why_not` says what stops her."""
    o = await C._db().ld_orders.find_one({"id": oid}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Order not found")
    cfg = await get_config()
    ranked = await D.ranked(o, cfg, now())
    free = {p["id"] for p in ranked}
    rank = {p["id"]: i for i, p in enumerate(ranked)}
    out = []
    pilot = o.get("source") == "pilot"  # pilot leads can go to any active Pro, even outside her pincode
    async for p in C._db().ld_pros.find({"status": "active"} if pilot else {"status": "active", "pincode": o["pincode"]}, {"_id": 0}):
        why = ""
        if p["id"] not in free:
            if not p.get("online"):
                why = "Offline"
            elif p.get("holiday_until"):
                why = "On holiday"
            elif C.needs_iron_unlock(o) and not p.get("unlock", {}).get("iron"):
                why = "Cannot iron yet"
            elif o["speed"] in ("express", "tez") and not p.get("unlock", {}).get("express"):
                why = "Cannot do express yet"
            else:
                why = "No capacity left"
        km = D.distance_km(p, o)
        out.append({"id": p["id"], "name": p["name"], "level": p.get("level"), "points": p.get("points", 0), "open_grams": await D.open_grams(p["id"]), "available": p["id"] in free, "why_not": why,
                    "distance_km": round(km, 1) if km is not None else None, "rank": rank.get(p["id"], 999),
                    "pincode": p.get("pincode"), "other_pincode": p.get("pincode") != o["pincode"]})
    out.sort(key=lambda r: (r["other_pincode"], not r["available"], r["rank"], r["name"]))
    return out


# ---------------------------------------------------------------- Pros
@admin_router.get("/pros")
async def pros(status: str = "", admin: dict = Depends(admin_only)):
    f = {"status": status} if status else {}
    out = []
    async for p in C._db().ld_pros.find(f, {"_id": 0}).sort("created_at", -1).limit(300):
        kyc = p.get("kyc") or {}
        out.append({**{k: v for k, v in p.items() if k != "kyc"}, "kyc_docs": [k for k in ("aadhaar_front", "aadhaar_back", "pan_front") if kyc.get(k)], "kyc_status": kyc.get("status", "missing"), "balance": await C.balance(f"pro_payable:{p['id']}")})
    return out


class ProActIn(BaseModel):
    action: str                       # approve | suspend | reinstate | promote
    level: Optional[str] = None
    unlock_iron: Optional[bool] = None
    unlock_express: Optional[bool] = None
    capacity_kg: Optional[int] = None


@admin_router.post("/pros/{pid}")
async def pro_action(pid: str, body: ProActIn, admin: dict = Depends(admin_only)):
    db = C._db()
    p = await db.ld_pros.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Pro not found")
    cfg = await get_config()
    s = {}
    if body.action == "approve":
        kyc = p.get("kyc") or {}
        if not all(kyc.get(k) for k in ("aadhaar_front", "aadhaar_back", "pan_front")):
            raise HTTPException(400, "This Pro has not uploaded all three ID photos")
        s = {"status": "active", "kyc.status": "verified", "kyc.verified_by": admin["id"], "kyc.verified_at": iso(now()), "capacity_grams": p.get("capacity_grams") or cfg["default_capacity_grams"]}
    elif body.action == "reinstate":
        s = {"status": "active", "capacity_grams": p.get("capacity_grams") or cfg["default_capacity_grams"]}
    elif body.action == "suspend":
        s = {"status": "suspended", "online": False}
    elif body.action == "promote":
        s = {"level_override": body.level, "level": body.level} if body.level else {}
    else:
        raise HTTPException(400, "Unknown action")
    ov = dict(p.get("unlock_override") or {})
    if body.unlock_iron is not None:
        ov["iron"] = body.unlock_iron
    if body.unlock_express is not None:
        ov["express"] = body.unlock_express
    if ov:
        s["unlock_override"] = ov
        s["unlock"] = {"iron": bool(ov.get("iron")) or p.get("unlock", {}).get("iron", False), "express": bool(ov.get("express")) or p.get("unlock", {}).get("express", False)}
    if body.capacity_kg:
        s["capacity_grams"] = body.capacity_kg * 1000
    if s:
        await db.ld_pros.update_one({"id": pid}, {"$set": s})
    if body.action == "approve":
        await notify(p["user_id"], "booking_update", "You're approved", "Go online to start getting jobs.", "/pro", must_see=True)
    await audit(admin, f"pro_{body.action}", "ld_pro", pid)
    return await db.ld_pros.find_one({"id": pid}, {"_id": 0})


class SpecialGrantIn(BaseModel):
    granted: bool
    max_km: int = Field(default=15, ge=1, le=60)       # the furthest the Pro may set her own radius


@admin_router.post("/pros/{pid}/special")
async def pro_special(pid: str, body: SpecialGrantIn, admin: dict = Depends(admin_only)):
    """Give a Pro special access: she may take jobs outside her own pincode, by a radius she sets or anywhere in Gurugram. Helps while there are few Pros."""
    db = C._db()
    p = await db.ld_pros.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Pro not found")
    old = p.get("special") or {}
    if body.granted:
        s = {"granted": True, "max_km": body.max_km, "all_gurgaon": bool(old.get("all_gurgaon")), "radius_km": min(old.get("radius_km") or 0, body.max_km), "granted_by": admin.get("name") or admin["id"], "granted_at": iso(now())}
    else:
        s = {"granted": False, "max_km": old.get("max_km", 15), "all_gurgaon": False, "radius_km": 0}
    await db.ld_pros.update_one({"id": pid}, {"$set": {"special": s}})
    if body.granted and not old.get("granted"):
        await notify(p["user_id"], "booking_update", "Special access", f"You can now take jobs outside your pincode. Open Me to choose how far you will go (up to {body.max_km} km, or all of Gurugram).", "/pro", must_see=True)
    await audit(admin, "pro_special_on" if body.granted else "pro_special_off", "ld_pro", pid, {"max_km": body.max_km})
    return {"ok": True, "special": s}


# ---------------------------------------------------------------- customers
@admin_router.get("/customers")
async def customers(q: str = "", admin: dict = Depends(admin_only)):
    f = {"role": "customer", "status": {"$ne": "guest"}}
    if q.strip():
        f["$or"] = [{"mobile": {"$regex": q.strip()}}, {"name": {"$regex": q.strip(), "$options": "i"}}]
    out = []
    async for u in C._db().users.find(f, {"_id": 0, "pin_hash": 0}).sort("created_at", -1).limit(100):
        prof = await C._db().ld_customers.find_one({"user_id": u["id"]}, {"_id": 0}) or {}
        out.append({"id": u["id"], "name": u["name"], "mobile": u["mobile"], "flat": prof.get("flat", ""), "address": prof.get("address", ""), "pincode": prof.get("pincode", ""), "orders": await C._db().ld_orders.count_documents({"customer_id": u["id"]}),
                    "credits": max(0, await C.balance(f"cust_credit:{u['id']}"))})
    return out


WALLET_KINDS = {"topup": "Wallet top-up", "order_pay": "Paid for an order", "refund": "Refund", "referral": "Referral credit", "goodwill": "Goodwill credit", "credit": "Credit"}


@admin_router.get("/customers/{cid}")
async def customer_detail(cid: str, admin: dict = Depends(admin_only)):
    """One customer in full: who they are, how much they have spent, every order, wallet history, claims and ratings."""
    db = C._db()
    u = await db.users.find_one({"id": cid, "role": "customer"}, {"_id": 0, "pin_hash": 0})
    if not u:
        raise HTTPException(404, "Customer not found")
    prof = await db.ld_customers.find_one({"user_id": cid}, {"_id": 0}) or {}
    orders = [_clean(o) async for o in db.ld_orders.find({"customer_id": cid}, {"_id": 0}).sort("created_at", -1).limit(200)]
    done = [o for o in orders if o["status"] in ("delivered", "closed", "claim_open")]
    spent = sum(o.get("final_paid", o.get("paid", 0)) for o in done)
    rated = [o["rating"] for o in orders if o.get("rating")]
    wallet = [{"at": e["at"], "kind": e["kind"], "label": WALLET_KINDS.get(e["kind"], e["kind"].replace("_", " ").capitalize()), "amount": e["credit"] - e["debit"]}
              async for e in db.ld_ledger.find({"account": f"cust_credit:{cid}"}, {"_id": 0}).sort("at", -1).limit(40)]
    claims = [{"id": c["id"], "order_no": c.get("order_no", ""), "status": c.get("status", ""), "kind": c.get("kind", c.get("type", "")), "at": c.get("created_at", c.get("at", ""))} async for c in db.ld_claims.find({"customer_id": cid}, {"_id": 0}).sort("created_at", -1).limit(20)]
    uses = [{"code": x.get("code", ""), "status": x.get("status", ""), "at": x.get("at", x.get("created_at", ""))} async for x in db.ld_coupon_uses.find({"customer_id": cid}, {"_id": 0}).limit(20)]
    by_status: dict = {}
    for o in orders:
        by_status[o["status"]] = by_status.get(o["status"], 0) + 1
    return {"id": cid, "name": u["name"], "mobile": u["mobile"], "email": u.get("email", ""), "joined": u.get("created_at", prof.get("created_at", "")), "last_login": u.get("last_login_at", ""),
            "google": bool(u.get("google_linked")), "referral_code": prof.get("referral_code", ""), "referred_by": prof.get("referred_by", ""),
            "address": {"pincode": prof.get("pincode", ""), "flat": prof.get("flat", ""), "address": prof.get("address", ""), "landmark": prof.get("landmark", ""), "lat": prof.get("lat"), "lng": prof.get("lng")},
            "wallet": await C.wallet_balance(cid),
            "stats": {"orders": len(orders), "completed": len(done), "cancelled": by_status.get("cancelled", 0), "active": sum(1 for o in orders if o["status"] in ACTIVE_STATUSES), "spent": spent,
                      "avg_order": spent // len(done) if done else 0, "kg": sum(o.get("final_grams") or o.get("est_grams", 0) for o in done), "avg_rating_given": round(sum(rated) / len(rated), 1) if rated else None,
                      "first_order": orders[-1]["created_at"] if orders else "", "last_order": orders[0]["created_at"] if orders else ""},
            "orders": [{k: o.get(k) for k in ("id", "no", "service", "speed", "est_grams", "final_grams", "status", "paid", "pickup_at", "created_at", "rating", "pincode")} | {"slot": (o.get("slot") or {}).get("label", "")} for o in orders[:50]],
            "wallet_history": wallet, "claims": claims, "coupons": uses}


# ---------------------------------------------------------------- areas (pincodes)
@admin_router.get("/areas")
async def areas(admin: dict = Depends(admin_only)):
    """Every pincode we have a Pro, an order or a waitlist request in."""
    db = C._db()
    rows = {}
    def row(pin):
        return rows.setdefault(pin, {"pincode": pin, "pros": 0, "pros_online": 0, "pending_pros": 0, "orders": 0, "waitlist": 0})
    async for p in db.ld_pros.find({}, {"_id": 0, "pincode": 1, "status": 1, "online": 1}):
        r = row(p["pincode"])
        if p["status"] == "active":
            r["pros"] += 1
            r["pros_online"] += 1 if p.get("online") else 0
        elif p["status"] == "applied":
            r["pending_pros"] += 1
    async for o in db.ld_orders.find({}, {"_id": 0, "pincode": 1}):
        row(o["pincode"])["orders"] += 1
    wl = [w async for w in db.ld_waitlist.find({}, {"_id": 0}).sort("at", -1).limit(300)]
    for w in wl:
        row(w["pincode"])["waitlist"] += 1
    checks = await _pincode_checks(db)
    for r in rows.values():
        r["checks"], r["people"] = 0, 0
    for pin, v in checks["by_pincode"].items():
        r = row(pin)
        r.setdefault("checks", 0), r.setdefault("people", 0)
        r["checks"], r["people"] = v["checks"], len(v["people"])
    return {"areas": sorted(rows.values(), key=lambda r: (-r.get("checks", 0), -r["waitlist"], r["pincode"])), "waitlist": wl, "checks": checks["summary"]}


async def _pincode_checks(db) -> dict:
    """How many people checked their pincode: today, the last 7 and 30 days (IST days), a 14 day chart and a count per pincode over 30 days. People are counted by the hashed visitor."""
    t = now()
    today0 = ist(t).replace(hour=0, minute=0, second=0, microsecond=0)
    since = iso(today0 - timedelta(days=29))
    rows = [c async for c in db.ld_pincode_checks.find({"at": {"$gte": since}}, {"_id": 0, "pincode": 1, "serviceable": 1, "visitor": 1, "at": 1, "src": 1})]
    def window(days: int) -> dict:
        start = iso(today0 - timedelta(days=days - 1))
        rs = [c for c in rows if c["at"] >= start]
        return {"checks": len(rs), "people": len({c["visitor"] for c in rs}), "served": sum(1 for c in rs if c["serviceable"]), "landing": sum(1 for c in rs if c.get("src") == "landing")}
    per_day = {}
    for c in rows:
        d = ist(parse(c["at"])).date().isoformat()
        e = per_day.setdefault(d, {"checks": 0, "people": set()})
        e["checks"] += 1
        e["people"].add(c["visitor"])
    days = []
    for i in range(13, -1, -1):
        d = (today0 - timedelta(days=i)).date().isoformat()
        e = per_day.get(d)
        days.append({"date": d, "checks": e["checks"] if e else 0, "people": len(e["people"]) if e else 0})
    by_pin = {}
    for c in rows:
        e = by_pin.setdefault(c["pincode"], {"checks": 0, "people": set()})
        e["checks"] += 1
        e["people"].add(c["visitor"])
    return {"summary": {"today": window(1), "week": window(7), "month": window(30), "days": days}, "by_pincode": by_pin}


@admin_router.get("/kyc/{pid}/{doc}")
async def kyc_image(pid: str, doc: str, admin: dict = Depends(admin_only)):
    """A Pro's ID photo. Only admins can open these, and each look is written to the audit log."""
    if doc not in ("aadhaar_front", "aadhaar_back", "pan_front"):
        raise HTTPException(404, "Not found")
    p = await C._db().ld_pros.find_one({"id": pid}, {"_id": 0, "kyc": 1})
    fid = ((p or {}).get("kyc") or {}).get(doc)
    up = await C._db().uploads.find_one({"id": fid}) if fid else None
    if not up:
        raise HTTPException(404, "Not found")
    try:
        body = await run_in_threadpool(get_object, up.get("storage") or "emergent", up["path"])
    except StorageError:
        raise HTTPException(502, "Could not load the image")
    await audit(admin, "view_kyc", "ld_pro", pid, {"doc": doc})
    return Response(body, media_type=up["content_type"], headers={"Cache-Control": "private, no-store"})


# ---------------------------------------------------------------- claims
@admin_router.get("/claims")
async def claims(status: str = "open", admin: dict = Depends(admin_only)):
    out = []
    async for c in C._db().ld_claims.find({"status": status} if status else {}, {"_id": 0}).sort("at", -1).limit(100):
        cu = await C._db().users.find_one({"id": c["customer_id"]}, {"_id": 0, "name": 1, "mobile": 1}) or {}
        out.append({**c, "customer": cu.get("name", ""), "mobile": cu.get("mobile", "")})
    return out


class ResolveIn(BaseModel):
    decision: str                 # upheld | rejected
    amount: int = Field(default=0, ge=0, le=1000000)
    note: str = Field(default="", max_length=300)


@admin_router.post("/claims/{cid}/resolve")
async def resolve(cid: str, body: ResolveIn, admin: dict = Depends(admin_only)):
    db = C._db()
    cl = await db.ld_claims.find_one({"id": cid, "status": "open"}, {"_id": 0})
    if not cl:
        raise HTTPException(404, "Open claim not found")
    if body.decision not in ("upheld", "rejected"):
        raise HTTPException(400, "Choose upheld or rejected")
    cfg = await get_config()
    o = await db.ld_orders.find_one({"id": cl["order_id"]}, {"_id": 0})
    amt = 0
    if body.decision == "upheld":
        amt = min(body.amount, cfg["claim_order_cap"])
        if amt:
            await C.post("claim", o["id"], [("claims", amt, 0), (f"cust_credit:{o['customer_id']}", 0, amt)])
        if o.get("pro_id"):
            await D.add_points(o["pro_id"], cfg["points"]["claim_upheld"], "claim upheld")
    await db.ld_claims.update_one({"id": cid}, {"$set": {"status": body.decision, "paid": amt, "resolved_by": admin["id"], "resolved_at": iso(now()), "resolution_note": body.note}})
    if o["status"] == "claim_open":
        await move(o, "closed", admin, f"Claim {body.decision}")
    await notify(o["customer_id"], "booking_update", "Your problem was reviewed", f"{'Rs ' + str(amt // 100) + ' added to your credits. ' if amt else ''}{body.note}", f"/orders/{o['id']}", must_see=True)
    await audit(admin, f"claim_{body.decision}", "ld_claim", cid, {"amount": amt})
    return {"ok": True, "paid": amt}


# ---------------------------------------------------------------- money
@admin_router.get("/money")
async def money(admin: dict = Depends(admin_only)):
    db = C._db()
    accts = {}
    async for e in db.ld_ledger.find({}, {"_id": 0, "account": 1, "debit": 1, "credit": 1}):
        a = e["account"].split(":")[0]
        accts[a] = accts.get(a, 0) + e["credit"] - e["debit"]
    recent = [e async for e in db.ld_ledger.find({}, {"_id": 0}).sort("at", -1).limit(60)]
    return {"trial": await C.trial_balance(), "accounts": accts, "recent": recent}


# ---------------------------------------------------------------- Pro payouts (paid by hand)
async def _pro_names(ids):
    return {p["id"]: p async for p in C._db().ld_pros.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "name": 1, "mobile": 1, "upi": 1, "user_id": 1})}


@admin_router.get("/payouts")
async def payouts(admin: dict = Depends(admin_only)):
    """Who to pay and how much. `requests` are what Pros asked for; `owed` is every Pro's full balance, for paying without a request."""
    db = C._db()
    reqs = [r async for r in db.ld_payouts.find({"status": "requested"}, {"_id": 0}).sort("requested_at", 1)]
    paid = [r async for r in db.ld_payouts.find({"status": "paid"}, {"_id": 0}).sort("paid_at", -1).limit(50)]
    pros = await _pro_names({r["pro_id"] for r in reqs + paid})
    owed, held = [], {}
    for r in reqs:
        held[r["pro_id"]] = held.get(r["pro_id"], 0) + r["amount"]
    async for p in db.ld_pros.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1, "mobile": 1, "upi": 1}):
        bal = await C.balance(f"pro_payable:{p['id']}")
        if bal > 0:
            owed.append({"pro_id": p["id"], "name": p["name"], "mobile": p.get("mobile", ""), "upi": p.get("upi", ""), "balance": bal, "requested": held.get(p["id"], 0)})
    view = lambda r: {**r, "name": pros.get(r["pro_id"], {}).get("name", ""), "mobile": pros.get(r["pro_id"], {}).get("mobile", "")}
    return {"requests": [view(r) for r in reqs], "owed": sorted(owed, key=lambda o: -o["balance"]), "paid": [view(r) for r in paid],
            "to_pay_total": sum(r["amount"] for r in reqs), "owed_total": sum(o["balance"] for o in owed)}


class PaidIn(BaseModel):
    reference: str = Field(default="", max_length=80)       # the UPI reference or UTR, for your records


async def _settle(doc: dict, admin: dict, reference: str):
    """Takes the money off the Pro's balance. The ledger entry is written once; a second click does nothing."""
    db = C._db()
    got = await db.ld_payouts.find_one_and_update({"id": doc["id"], "status": {"$in": ["requested", "new"]}}, {"$set": {"status": "paying"}})
    if not got:
        raise HTTPException(409, "That payout is already done")
    bal = await C.balance(f"pro_payable:{doc['pro_id']}")
    if doc["amount"] > bal:
        await db.ld_payouts.update_one({"id": doc["id"]}, {"$set": {"status": got["status"]}})
        raise HTTPException(400, f"The Pro's balance is now Rs {bal / 100:g}, less than this payout")
    await C.post("payout", doc["id"], [(f"pro_payable:{doc['pro_id']}", doc["amount"], 0), ("gateway", 0, doc["amount"])])
    await db.ld_payouts.update_one({"id": doc["id"]}, {"$set": {"status": "paid", "paid_at": iso(now()), "paid_by": admin.get("name") or admin.get("id"), "reference": reference.strip()}})
    p = await db.ld_pros.find_one({"id": doc["pro_id"]}, {"_id": 0, "user_id": 1})
    if p:
        await notify(p["user_id"], "booking_update", "Payout sent", f"Rs {doc['amount'] // 100} was sent to your UPI ID {doc.get('upi', '')}.", "/pro", must_see=True)
    await audit(admin, "payout_paid", "ld_payout", doc["id"], {"pro": doc["pro_id"], "amount": doc["amount"], "reference": reference})


@admin_router.post("/payouts/{pid}/paid")
async def payout_paid(pid: str, body: PaidIn, admin: dict = Depends(admin_only)):
    doc = await C._db().ld_payouts.find_one({"id": pid}, {"_id": 0})
    if not doc:
        raise HTTPException(404, "Payout not found")
    await _settle(doc, admin, body.reference)
    return {"ok": True}


class RejectIn(BaseModel):
    reason: str = Field(default="", max_length=200)


@admin_router.post("/payouts/{pid}/reject")
async def payout_reject(pid: str, body: RejectIn, admin: dict = Depends(admin_only)):
    db = C._db()
    doc = await db.ld_payouts.find_one_and_update({"id": pid, "status": "requested"}, {"$set": {"status": "rejected", "rejected_at": iso(now()), "reason": body.reason.strip()}})
    if not doc:
        raise HTTPException(409, "That payout is already done")
    p = await db.ld_pros.find_one({"id": doc["pro_id"]}, {"_id": 0, "user_id": 1})
    if p:
        await notify(p["user_id"], "booking_update", "Payout not sent", body.reason.strip() or "TezHelp could not send this payout. Please check your UPI ID and ask again.", "/pro", must_see=True)
    await audit(admin, "payout_rejected", "ld_payout", pid, {"reason": body.reason})
    return {"ok": True}


class PayBalanceIn(BaseModel):
    pro_id: str
    amount: int = Field(ge=100)
    reference: str = Field(default="", max_length=80)


@admin_router.post("/payouts/pay-balance")
async def pay_balance(body: PayBalanceIn, admin: dict = Depends(admin_only)):
    """You paid a Pro without a request (for example the whole balance). Records it and takes it off their balance."""
    db = C._db()
    p = await db.ld_pros.find_one({"id": body.pro_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Pro not found")
    doc = {"id": uid(), "pro_id": p["id"], "amount": body.amount, "upi": p.get("upi", ""), "status": "new", "requested_at": iso(now()), "manual": True}
    await db.ld_payouts.insert_one(dict(doc))
    try:
        await _settle(doc, admin, body.reference)
    except HTTPException:
        await db.ld_payouts.delete_one({"id": doc["id"]})
        raise
    return {"ok": True}


# ---------------------------------------------------------------- prices and settings
@admin_router.get("/config")
async def get_cfg(admin: dict = Depends(admin_only)):
    return await get_config()


class ConfigIn(BaseModel):
    prices: Optional[dict] = None
    coupons: Optional[list] = None
    referral_credit: Optional[int] = None
    late_credit: Optional[int] = None
    cutoff: Optional[dict] = None
    offer_minutes: Optional[dict] = None
    default_capacity_grams: Optional[int] = None
    gst: Optional[dict] = None
    trust_fee: Optional[dict] = None
    min_order_grams: Optional[dict] = None
    ambassador: Optional[dict] = None
    pilot: Optional[dict] = None
    reviews: Optional[dict] = None
    apps: Optional[dict] = None
    slots_off: Optional[dict] = None
    cancel: Optional[dict] = None
    reschedule: Optional[dict] = None
    advance_days: Optional[int] = None
    dispatch_lead_hours: Optional[int] = None
    problem_window_hours: Optional[int] = None
    claim_order_cap: Optional[int] = None
    claim_item_multiple: Optional[int] = None


def _clean_coupon(c: dict, seen: set) -> dict:
    code = str(c.get("code", "")).strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3,20}", code):
        raise HTTPException(400, "A coupon code is 3 to 20 letters or numbers, no spaces")
    if code in seen:
        raise HTTPException(400, f"{code} is listed twice")
    seen.add(code)
    typ = c.get("type") or "flat"
    if typ not in ("flat", "percent"):
        raise HTTPException(400, "A coupon is either a flat amount or a percentage")
    out = {"code": code, "type": typ, "active": bool(c.get("active", True)), "first_order_only": bool(c.get("first_order_only")), "public": bool(c.get("public")),
           "per_user_limit": max(1, int(c.get("per_user_limit") or 1)), "note": str(c.get("note", ""))[:120]}
    if typ == "flat":
        if int(c.get("amount") or 0) <= 0:
            raise HTTPException(400, f"{code}: enter the amount off")
        out["amount"] = int(c["amount"])
    else:
        pct = float(c.get("percent") or 0)
        if not 0 < pct <= 100:
            raise HTTPException(400, f"{code}: the percentage must be between 1 and 100")
        out["percent"] = pct
        if c.get("max_discount"):
            out["max_discount"] = int(c["max_discount"])
    for k in ("usage_limit", "budget", "min_order"):
        if c.get(k):
            if int(c[k]) <= 0:
                raise HTTPException(400, f"{code}: {k.replace('_', ' ')} must be above zero")
            out[k] = int(c[k])
    for k in ("starts_at", "expires_at"):
        if c.get(k):
            try:
                datetime.fromisoformat(str(c[k])[:10])
            except ValueError:
                raise HTTPException(400, f"{code}: dates look like 2026-12-31")
            out[k] = str(c[k])[:10]
    if out.get("starts_at") and out.get("expires_at") and out["expires_at"] < out["starts_at"]:
        raise HTTPException(400, f"{code}: the end date is before the start date")
    if c.get("services"):
        out["services"] = [x for x in SERVICES if x in c["services"] or (x == "iron_piece" and "iron_only" in c["services"])]
    return out


@admin_router.put("/config")
async def put_cfg(body: ConfigIn, admin: dict = Depends(admin_only)):
    sets = {k: v for k, v in body.model_dump().items() if v is not None}
    if "prices" in sets:
        clean = {}
        for sv in SERVICES:
            for sp in C.speeds_of(sv):
                r = sets["prices"].get(sv, {}).get(sp)
                if r is None:
                    continue
                cust = int(r.get("customer", 0))
                if "commission_pct" in r:
                    pct = float(r["commission_pct"])
                else:   # an old-style fixed Pro rate: turn it into a percentage
                    pct = round((cust - int(r.get("pro", 0))) * 100 / cust, 1) if cust else -1
                if cust <= 0 or not 0 <= pct <= 90:
                    raise HTTPException(400, "Each price needs a customer rate, and a TezHelp share between 0% and 90%")
                clean.setdefault(sv, {})[sp] = {"customer": cust, "commission_pct": pct}
        sets["prices"] = clean
    if "gst" in sets:
        g = sets["gst"]
        pct = float(g.get("pct", 0))
        gstin = str(g.get("gstin", "")).strip().upper()
        spct = float(g.get("service_pct", 0))
        if not (0 <= pct <= 28 and 0 <= spct <= 28):
            raise HTTPException(400, "GST must be between 0% and 28%")
        if gstin and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", gstin):
            raise HTTPException(400, "That GSTIN does not look right. It has 15 letters and numbers, like 09ABCDE1234F1Z5")
        digits = lambda k, d: re.sub(r"\D", "", str(g.get(k, d)))[:8] or d
        sets["gst"] = {"pct": pct, "service_pct": spct, "gstin": gstin, "sac": digits("sac", "999799"), "service_sac": digits("service_sac", "999711")}
    if "trust_fee" in sets:
        amt = int(sets["trust_fee"].get("amount", 0))
        if not 0 <= amt <= 50000:
            raise HTTPException(400, "The Trust & Safety Fee can be from Rs 0 to Rs 500 per order")
        sets["trust_fee"] = {"amount": amt}
    if "reviews" in sets:
        out = {k: str((sets["reviews"] or {}).get(k, "")).strip() for k in ("google_url", "instagram_url", "facebook_url", "youtube_url")}
        if any(v and (not v.startswith(("http://", "https://")) or len(v) > 300 or " " in v) for v in out.values()):
            raise HTTPException(400, "Each link must be a full web address starting with https://")
        sets["reviews"] = out
    if "apps" in sets:
        out = {k: str((sets["apps"] or {}).get(k, "")).strip() for k in ("android_url", "ios_url")}
        if any(v and (not v.startswith(("http://", "https://")) or len(v) > 300 or " " in v) for v in out.values()):
            raise HTTPException(400, "Each app link must be a full web address starting with https://")
        sets["apps"] = out
    if "pilot" in sets:
        m = sets["pilot"]
        cur = (await C.get_config())["pilot"]
        out = {k: str(m.get(k, cur.get(k, ""))).strip() for k in set(cur) | {"mode"}}
        if out["mode"] not in ("login", "pilot"):
            raise HTTPException(400, "Choose the login flow or the Pilot flow")
        digits = "".join(ch for ch in out["whatsapp"] if ch.isdigit())
        if out["whatsapp"] and not 10 <= len(digits) <= 15:
            raise HTTPException(400, "Enter the WhatsApp number with country code, for example 919876543210")
        out["whatsapp"] = digits
        if out["upi_id"] and not re.fullmatch(r"[\w.\-]{2,}@[A-Za-z0-9]{2,}", out["upi_id"]):
            raise HTTPException(400, "Enter a UPI ID such as tezhelp@okhdfcbank")
        if len(out["payee"]) > 40 or len(out["greeting"]) > 800 or not all(out[k].startswith(("http://", "https://")) for k in ("site_url", "api_url")):
            raise HTTPException(400, "Check the payee name, the message and the website addresses")
        sets["pilot"] = out
    if "ambassador" in sets:
        m = sets["ambassador"]
        cur = (await C.get_config())["ambassador"]
        out = {"enabled": bool(m.get("enabled", cur["enabled"])), "valid_days": int(m.get("valid_days", cur["valid_days"])),
               "free_grams": {sv: int((m.get("free_grams") or cur["free_grams"]).get(sv, 0)) for sv in AMB_SERVICES},
               "rate": {sv: int((m.get("rate") or cur["rate"]).get(sv, 0)) for sv in AMB_SERVICES}}
        if not 1 <= out["valid_days"] <= 3650 or any(not 0 <= g <= 1000000 for g in out["free_grams"].values()) or any(not 100 <= r <= 100000 for r in out["rate"].values()):
            raise HTTPException(400, "Valid for 1 to 3,650 days, up to 1,000 free kg a month, and a rate of Rs 1 to Rs 1,000 a kg")
        sets["ambassador"] = out
    if "min_order_grams" in sets:
        m = sets["min_order_grams"]
        cfg0 = await C.get_config()
        cur_mo = cfg0["min_order_grams"]            # a service the form did not send keeps its current minimum
        mo = {sv: {sp: int(((m.get(sv) or {}).get(sp, cur_mo.get(sv, {}).get(sp, 5000)))) for sp in C.speeds_of(sv)} for sv in SERVICES}
        if any(not 1 <= C.pieces_of(g) <= int(cfg0["max_pieces"][sp]) for sp, g in mo["iron_piece"].items()):
            raise HTTPException(400, "The minimum for ironing is 1 piece up to the most allowed in one order (60, or 15 for Tez)")
        mo["iron_piece"] = {sp: C.pieces_of(g) * C.PIECE_GRAMS for sp, g in mo["iron_piece"].items()}
        if any(not 500 <= g <= 30000 for sv, d in mo.items() if sv != "iron_piece" for g in d.values()):
            raise HTTPException(400, "The minimum order is 0.5 kg to 30 kg for each service and speed")
        sets["min_order_grams"] = mo
    if "coupons" in sets:
        seen: set = set()
        sets["coupons"] = [_clean_coupon(c, seen) for c in sets["coupons"]]
    if "slots_off" in sets:
        cfg0 = await get_config()
        off = {}
        for sp in C.ALL_SPEEDS:
            valid = {s for s, _ in cfg0["slots"][sp]}
            off[sp] = [s for s in (sets["slots_off"].get(sp) or []) if s in valid]
        sets["slots_off"] = off
    def rng(k, lo, hi, what):
        if k in sets and not lo <= int(sets[k]) <= hi:
            raise HTTPException(400, f"{what} must be between {lo} and {hi}")
    rng("advance_days", 1, 60, "Days ahead"), rng("dispatch_lead_hours", 1, 168, "Hours before pickup that Pros see an order"), rng("problem_window_hours", 1, 720, "Problem report window (hours)")
    rng("claim_order_cap", 0, 5_000_000, "Claim cap per order"), rng("claim_item_multiple", 1, 100, "Claim item multiple")
    if "cutoff" in sets:
        cur = (await get_config())["cutoff"]
        for sp in C.ALL_SPEEDS:
            t = str((sets["cutoff"] or {}).get(sp) or cur[sp])
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
                raise HTTPException(400, "Cut-off times look like 23:55")
            cur[sp] = t
        sets["cutoff"] = cur
    if "cancel" in sets:
        c = sets["cancel"]
        until = c.get("until", "assigned")
        if until not in ("booked", "assigned"):
            raise HTTPException(400, "Cancelling is allowed until the order is booked or until a Pro is assigned")
        fh, fee = float(c.get("free_hours") or 0), int(c.get("fee") or 0)
        if not 0 <= fh <= 72 or not 0 <= fee <= 100000:
            raise HTTPException(400, "Free cancellation hours are 0 to 72 and the fee is up to Rs 1,000")
        sets["cancel"] = {"until": until, "free_hours": fh, "fee": fee}
    if "reschedule" in sets:
        r = sets["reschedule"]
        mt, mh = int(r.get("max_times") or 0), float(r.get("min_hours") or 0)
        if not 0 <= mt <= 10 or not 0 <= mh <= 72:
            raise HTTPException(400, "Reschedules are 0 to 10 times, closing 0 to 72 hours before pickup")
        sets["reschedule"] = {"enabled": bool(r.get("enabled", True)), "max_times": mt, "min_hours": mh}
    flat = {}
    for k, v in sets.items():
        if k in ("gst", "trust_fee", "cancel", "reschedule", "ambassador", "pilot"):
            for gk, gv in v.items():
                flat[f"{k}.{gk}"] = gv
        elif k == "prices":
            for sv, d in v.items():
                for sp, e in d.items():
                    flat[f"prices.{sv}.{sp}"] = e
        else:
            flat[k] = v
    if flat:
        await C._db().ld_config.update_one({"id": "global"}, {"$set": flat}, upsert=True)
    await audit(admin, "config", "ld_config", "global", {"keys": list(sets)})
    return await get_config()


@admin_router.get("/coupons")
async def coupons(admin: dict = Depends(admin_only)):
    """Every coupon with how much it has been used, what it has cost and why it is (or is not) live."""
    cfg = await get_config()
    out = []
    for c in cfg["coupons"]:
        st = await coupon_stats(c["code"])
        customers = len(await C._db().ld_coupon_uses.distinct("customer_id", {"code": c["code"].upper(), "status": "used"}))
        out.append({**c, "uses": st["uses"], "spent": st["spent"], "customers": customers, "state": coupon_state(c, st),
                    "uses_left": max(0, int(c["usage_limit"]) - st["uses"]) if c.get("usage_limit") else None,
                    "budget_left": max(0, int(c["budget"]) - st["spent"]) if c.get("budget") else None})
    return out


@admin_router.get("/coupons/{code}/uses")
async def coupon_uses(code: str, admin: dict = Depends(admin_only)):
    rows = []
    async for u in C._db().ld_coupon_uses.find({"code": code.upper()}, {"_id": 0}).sort("at", -1).limit(300):
        o = await C._db().ld_orders.find_one({"id": u["order_id"]}, {"_id": 0, "no": 1, "status": 1}) or {}
        rows.append({**u, "order_no": o.get("no", ""), "order_status": o.get("status", "")})
    return rows


# ---------------------------------------------------------------- background loop
async def tick(at=None):
    await D.dispatch_tick(at)
    at = at or now()
    cfg = await get_config()
    db = C._db()
    # late-risk: two hours to the deliver-by time and still not out for delivery
    async for o in db.ld_orders.find({"status": {"$in": ["booked", "assigned", "picked_up", "washing", "ready"]}, "late_risk": {"$ne": True}}, {"_id": 0}):
        if parse(o["deliver_by"]) - at < timedelta(hours=2):
            await db.ld_orders.update_one({"id": o["id"]}, {"$set": {"late_risk": True}})
            await D.raise_alert("late_risk", o["id"], f"{o['no']} may miss its delivery time", "late")
    # an assigned job whose Pro went offline
    async for o in db.ld_orders.find({"status": "assigned"}, {"_id": 0}):
        p = await db.ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0})
        if p and not p.get("online") and parse(o["pickup_at"]) - at < timedelta(hours=1):
            await D.raise_alert("pro_offline", o["id"], f"{p['name']} is offline with {o['no']} due soon", p["id"])
    try:
        from ld_chat import remind_slow_replies
    except ModuleNotFoundError:
        from backend.ld_chat import remind_slow_replies
    await remind_slow_replies(at)
    # delivered and not reported for 48 h: close it
    cut = iso(at - timedelta(hours=cfg["problem_window_hours"]))
    async for o in db.ld_orders.find({"status": "delivered", "delivered_at": {"$lt": cut}}, {"_id": 0}):
        await move(o, "closed", {"role": "system", "name": "TezHelp"}, "48 hours passed")


async def loop():
    while True:
        try:
            await tick()
        except Exception:
            logger.exception("laundry loop failed")
        await asyncio.sleep(LOOP_SECONDS)


# ---------------------------------------------------------------- ambassadors
class AmbassadorIn(BaseModel):
    mobile: str = Field(min_length=10, max_length=15)
    valid_days: Optional[int] = Field(default=None, ge=1, le=3650)
    note: str = Field(default="", max_length=200)


class AmbassadorEdit(BaseModel):
    active: Optional[bool] = None
    add_days: Optional[int] = Field(default=None, ge=1, le=3650)        # extend the expiry by this many days
    note: Optional[str] = Field(default=None, max_length=200)


async def _ambassador_view(row: dict, cfg: dict) -> dict:
    now_t = iso(C.now())
    free = cfg["ambassador"]["free_grams"]
    used = await C.ambassador_used(row["customer_id"])
    valid = row["active"] and row["starts_at"] <= now_t < row["expires_at"]
    return {**row, "status": "expired" if row["expires_at"] <= now_t else ("on" if row["active"] else "paused"), "valid_now": bool(valid),
            "used_grams": {sv: used.get(sv, 0) for sv in AMB_SERVICES}, "left_grams": {sv: max(0, int(free.get(sv, 0)) - used.get(sv, 0)) for sv in AMB_SERVICES}}


@admin_router.get("/ambassadors")
async def list_ambassadors(admin: dict = Depends(admin_only)):
    cfg = await C.get_config()
    rows = [r async for r in C._db().ld_ambassadors.find({}, {"_id": 0}).sort("created_at", -1).limit(500)]
    return {"program": cfg["ambassador"], "ambassadors": [await _ambassador_view(r, cfg) for r in rows]}


@admin_router.post("/ambassadors")
async def add_ambassador(body: AmbassadorIn, admin: dict = Depends(admin_only)):
    """Make a customer an ambassador from now, for the number of days set in Settings unless a different number is given."""
    db = C._db()
    digits = "".join(ch for ch in body.mobile if ch.isdigit())[-10:]
    u = await db.users.find_one({"mobile": {"$regex": f"{re.escape(digits)}$"}, "role": "customer"}, {"_id": 0, "pin_hash": 0}) if len(digits) == 10 else None
    if not u:
        raise HTTPException(404, "No customer has that mobile number")
    cfg = await C.get_config()
    days = body.valid_days or int(cfg["ambassador"]["valid_days"])
    t = C.now()
    existing = await db.ld_ambassadors.find_one({"customer_id": u["id"]}, {"_id": 0})
    if existing and existing["active"] and existing["expires_at"] > iso(t):
        raise HTTPException(409, "That customer is already an ambassador. Extend them instead.")
    row = {"id": uid(), "customer_id": u["id"], "name": u.get("name", ""), "mobile": u.get("mobile", digits), "active": True, "starts_at": iso(t), "expires_at": iso(t + timedelta(days=days)),
           "valid_days": days, "note": body.note.strip(), "created_at": iso(t), "created_by": admin.get("name", "admin")}
    if existing:
        await db.ld_ambassadors.update_one({"customer_id": u["id"]}, {"$set": {k: v for k, v in row.items() if k != "id"}})
        row["id"] = existing["id"]
    else:
        await db.ld_ambassadors.insert_one(dict(row))
    await audit(admin, "ambassador_add", "ld_ambassador", row["id"], {"customer": u["id"], "days": days})
    await notify(u["id"], "ambassador", "You are a TezHelp Ambassador", "You now get free next-day laundry every month. See your benefit in Account.", "/account")
    return await _ambassador_view(row, cfg)


@admin_router.post("/ambassadors/{aid}")
async def edit_ambassador(aid: str, body: AmbassadorEdit, admin: dict = Depends(admin_only)):
    db = C._db()
    row = await db.ld_ambassadors.find_one({"id": aid}, {"_id": 0})
    if not row:
        raise HTTPException(404, "Ambassador not found")
    sets: dict = {}
    if body.active is not None:
        sets["active"] = body.active
    if body.add_days:
        expired = row["expires_at"] <= iso(C.now())
        base = C.now() if expired else datetime.fromisoformat(row["expires_at"])      # an expired ambassador is extended from today
        sets["expires_at"] = iso(base + timedelta(days=body.add_days))
        if expired:
            sets["starts_at"] = iso(C.now())
    if body.note is not None:
        sets["note"] = body.note.strip()
    if not sets:
        raise HTTPException(400, "Nothing to change")
    await db.ld_ambassadors.update_one({"id": aid}, {"$set": sets})
    await audit(admin, "ambassador_edit", "ld_ambassador", aid, {k: v for k, v in sets.items() if k != "note"})
    return await _ambassador_view({**row, **sets}, await C.get_config())
