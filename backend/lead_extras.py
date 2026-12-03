"""Extra work found on site during a vendor's job. The crew member or vendor quotes it, Tez compares it with the original price,
the customer approves in the app and pays the quoted amount (plus TezHelp's margin). Big jumps go to admin first."""
import statistics
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only
    import backend.vendors as V
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only
    import vendors as V
try:
    from backend import llm
except ModuleNotFoundError:
    import llm

lead_extras_router = APIRouter(prefix="/api")
OPEN = ("pending_admin", "pending_customer")
MAX_OPEN = 3
ADMIN_RATIO = 0.6          # an extra above 60% of the original job price is checked by TezHelp first
ADMIN_ABS = 10000          # ...as is anything above this, whatever the job price
MAX_EXTRA = 50000


class LeadExtraIn(BaseModel):
    title: str = Field(min_length=3, max_length=80)
    note: str = Field(default="", max_length=300)
    amount_inr: float = Field(gt=0, le=MAX_EXTRA)       # the vendor's own price, same basis as their original quote


async def compare(lead: dict, amount: float, customer_amount: int) -> dict:
    """Tez's plain-numbers view for the customer. No AI guesswork: original price, share of it, and what similar extras cost."""
    orig = float((lead.get("payment") or {}).get("quote_inr") or (lead.get("accepted_quote") or {}).get("amount_inr") or 0)
    r = await db.te_requests.find_one({"_id": lead["request_id"]}, {"category": 1}) or {}
    past = [float(x["amount_inr"]) async for x in db.lead_extras.find({"category": r.get("category"), "status": "paid"}, {"amount_inr": 1}).limit(200)]
    median = round(statistics.median(past)) if len(past) >= 3 else None
    ratio = round(amount / orig, 2) if orig else None
    if (ratio is not None and ratio > ADMIN_RATIO) or amount > ADMIN_ABS:
        verdict = "very_high"
    elif (ratio is not None and ratio > 0.3) or (median and amount > 1.5 * median):
        verdict = "high"
    else:
        verdict = "fair"
    text = {"fair": "This looks reasonable next to your original job price.", "high": "This is on the high side. You can decline it or ask your provider to explain.",
            "very_high": "This is a big jump from your original price. TezHelp checks it before it reaches you."}[verdict]
    out = {"original_inr": orig, "ratio": ratio, "typical_inr": median, "verdict": verdict, "text": text, "customer_amount_inr": customer_amount}
    return out


async def _can_act(lead: dict, user: dict) -> None:
    if user["id"] != lead.get("vendor_id") and user["id"] != lead.get("crew_id"):
        raise HTTPException(404, "Job not found")


@lead_extras_router.post("/partner/leads/{lid}/extras")
async def submit(lid: str, body: LeadExtraIn, user: dict = Depends(partner_only)):
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Job not found")
    await _can_act(lead, user)
    if lead["status"] != "started":
        raise HTTPException(409, "Extra work can be added once the job has started")
    if await db.lead_extras.count_documents({"lead_id": lid, "status": {"$in": list(OPEN)}}) >= MAX_OPEN:
        raise HTTPException(409, f"Up to {MAX_OPEN} extra requests can be waiting at a time")
    price = V.customer_price(body.amount_inr, await V.vendor_margin(lead["vendor_id"]))
    cmp = await compare(lead, body.amount_inr, price)
    r = await db.te_requests.find_one({"_id": lead["request_id"]}) or {}
    status = "pending_admin" if cmp["verdict"] == "very_high" else "pending_customer"
    cmp["ai_note"] = await llm.note(llm.EXTRA_SYSTEM, f"Extra work: {body.title.strip()}. Provider's reason: {body.note.strip() or 'none given'}. Extra price for the customer: ₹{price}. Original job price: ₹{cmp['original_inr']:.0f}. "
                                    f"Extra is {int(cmp['ratio'] * 100) if cmp['ratio'] else 'unknown'}% of the original. Similar extras usually cost: {('₹' + str(cmp['typical_inr'])) if cmp['typical_inr'] else 'not enough data'}.",
                                    feature="extra_work", user_id=r.get("customer_id"))
    x = {"id": uid(), "lead_id": lid, "request_id": lead["request_id"], "vendor_id": lead["vendor_id"], "by": user["id"], "by_name": user["name"], "user_id": r.get("customer_id"),
         "category": r.get("category"), "title": body.title.strip(), "note": body.note.strip(), "amount_inr": float(body.amount_inr), "customer_price_inr": price, "comparison": cmp,
         "status": status, "created_at": now_iso(), "history": [{"at": now_iso(), "event": "submitted by " + user["name"]}]}
    await db.lead_extras.insert_one(dict(x))
    await V.log_event(lead["request_id"], "vendor", "extra_requested", f"Extra work asked for: {x['title']} (₹{price:,})", lid, {"verdict": cmp["verdict"]}, customer_visible=status == "pending_customer")
    if status == "pending_customer":
        await notify(r.get("customer_id", ""), "booking_update", "Extra work needs your approval", f"{x['title']}: ₹{price:,}. Tez has compared it with your original price.", "/te-requests")
    else:
        for a in await V._admins():
            await notify(a, "booking_update", "Large extra on a vendor job", f"{x['title']}: ₹{price:,} against an original ₹{cmp['original_inr']:,.0f}. Please review.", "/admin")
    x.pop("_id", None)
    return x


@lead_extras_router.post("/partner/leads/{lid}/extras/{xid}/cancel")
async def cancel(lid: str, xid: str, user: dict = Depends(partner_only)):
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Job not found")
    await _can_act(lead, user)
    res = await db.lead_extras.update_one({"id": xid, "lead_id": lid, "status": {"$in": list(OPEN)}}, {"$set": {"status": "cancelled", "closed_at": now_iso()}, "$push": {"history": {"at": now_iso(), "event": "cancelled"}}})
    if not res.modified_count:
        raise HTTPException(409, "This request can't be cancelled any more")
    return {"ok": True}


@lead_extras_router.get("/partner/leads/{lid}/extras")
async def list_for_partner(lid: str, user: dict = Depends(partner_only)):
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Job not found")
    await _can_act(lead, user)
    return await db.lead_extras.find({"lead_id": lid}, {"_id": 0, "comparison": 0, "customer_price_inr": 0}).sort("created_at", 1).to_list(20)


# ------------------------------------------------------------------ customer
async def _mine(lid: str, user: dict) -> dict:
    lead = await db.vendor_leads.find_one({"id": lid})
    r = await db.te_requests.find_one({"_id": (lead or {}).get("request_id"), "customer_id": user["id"]})
    if not lead or not r:
        raise HTTPException(404, "Job not found")
    return lead


@lead_extras_router.get("/te/jobs/{lid}/extras")
async def customer_list(lid: str, user: dict = Depends(current_user)):
    await _mine(lid, user)
    return await db.lead_extras.find({"lead_id": lid, "status": {"$ne": "pending_admin"}}, {"_id": 0, "amount_inr": 0, "by": 0}).sort("created_at", 1).to_list(20)


@lead_extras_router.post("/te/jobs/{lid}/extras/{xid}/approve")
async def approve(lid: str, xid: str, user: dict = Depends(current_user)):
    lead = await _mine(lid, user)
    x = await db.lead_extras.find_one({"id": xid, "lead_id": lid}, {"_id": 0})
    if not x or x["status"] != "pending_customer":
        raise HTTPException(409, "This request is no longer waiting for you")
    if lead["status"] != "started":
        raise HTTPException(409, "This job is no longer in progress")
    try:
        from backend.server import checkout_payload, create_order
    except ModuleNotFoundError:
        from server import checkout_payload, create_order
    order = await create_order(user, "lead_extra", xid, float(x["customer_price_inr"]), f"lextra:{xid}", f"Extra work · {x['title'][:40]}")
    await db.lead_extras.update_one({"id": xid}, {"$set": {"order_id": order["id"], "approved_at": now_iso()}, "$push": {"history": {"at": now_iso(), "event": "customer approved, payment started"}}})
    return {"payment": checkout_payload(order, user), "extra": x}


class DeclineIn(BaseModel):
    reason: str = Field(default="", max_length=200)


@lead_extras_router.post("/te/jobs/{lid}/extras/{xid}/decline")
async def decline(lid: str, xid: str, body: DeclineIn, user: dict = Depends(current_user)):
    lead = await _mine(lid, user)
    res = await db.lead_extras.update_one({"id": xid, "lead_id": lid, "status": "pending_customer"}, {"$set": {"status": "declined", "closed_at": now_iso(), "decline_reason": body.reason.strip()},
                                                                                                    "$push": {"history": {"at": now_iso(), "event": "customer declined"}}})
    if not res.modified_count:
        raise HTTPException(409, "This request is no longer waiting for you")
    x = await db.lead_extras.find_one({"id": xid}, {"_id": 0})
    await V.log_event(lead["request_id"], "customer", "extra_declined", f"Customer declined the extra: {x['title']}", lid, customer_visible=True)
    await notify(x["by"], "booking_update", "Extra work declined", f"The customer declined: {x['title']}. Continue with the original job.", "/partner")
    return {"ok": True}


async def apply_lead_extra_order(order: dict) -> dict:
    """After a VERIFIED payment. The status flip claims it once, so a repeated callback adds nothing."""
    x = await db.lead_extras.find_one({"id": order["ref_id"], "user_id": order["user_id"]}, {"_id": 0})
    if not x:
        raise HTTPException(404, "Extra work not found")
    res = await db.lead_extras.update_one({"id": x["id"], "status": {"$in": ["pending_customer", "declined", "cancelled"]}},
                                          {"$set": {"status": "paid", "paid_at": now_iso(), "amount_paid": order["amount"]}, "$push": {"history": {"at": now_iso(), "event": "paid"}}})
    if res.modified_count:
        await db.vendor_leads.update_one({"id": x["lead_id"]}, {"$inc": {"extras_vendor_inr": x["amount_inr"], "extras_paid_inr": order["amount"]}})
        await V.log_event(x["request_id"], "customer", "extra_paid", f"Customer approved and paid extra work: {x['title']} (₹{order['amount']:,.0f})", x["lead_id"], customer_visible=True)
        for who in {x["by"], x["vendor_id"]}:
            await notify(who, "booking_update", "Extra work approved and paid", f"{x['title']}: the customer paid. You can go ahead.", "/partner")
    return {"extra": await db.lead_extras.find_one({"id": x["id"]}, {"_id": 0}), "lead_id": x["lead_id"]}


# ------------------------------------------------------------------ admin
@lead_extras_router.get("/admin/vendor-leads/{lid}/extras")
async def admin_list(lid: str, admin: dict = Depends(admin_only)):
    return await db.lead_extras.find({"lead_id": lid}, {"_id": 0}).sort("created_at", 1).to_list(50)


class DecisionIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=200)


@lead_extras_router.post("/admin/lead-extras/{xid}/decision")
async def decide(xid: str, body: DecisionIn, admin: dict = Depends(admin_only)):
    x = await db.lead_extras.find_one({"id": xid}, {"_id": 0})
    if not x:
        raise HTTPException(404, "Not found")
    new = "pending_customer" if body.approve else "rejected"
    res = await db.lead_extras.update_one({"id": xid, "status": "pending_admin"}, {"$set": {"status": new, "decided_by": admin["id"], "decision_note": body.note.strip()}, "$push": {"history": {"at": now_iso(), "event": "admin " + ("approved" if body.approve else "rejected")}}})
    if not res.modified_count:
        raise HTTPException(409, "Already decided")
    if body.approve:
        await notify(x["user_id"], "booking_update", "Extra work needs your approval", f"{x['title']}: ₹{x['customer_price_inr']:,}.", "/te-requests")
    else:
        await notify(x["by"], "booking_update", "Extra work not approved", body.note.strip() or "TezHelp did not approve this extra.", "/partner")
    await audit(admin, "lead_extra_decision", "lead_extra", xid, {"approve": body.approve})
    return {"ok": True}


# ------------------------------------------------------------------ refund of a paid extra (admin)
class RefundIn(BaseModel):
    reason: str = Field(min_length=5, max_length=200)


@lead_extras_router.post("/admin/lead-extras/{xid}/refund")
async def refund_extra(xid: str, body: RefundIn, admin: dict = Depends(admin_only)):
    """Refund a paid extra in full to the customer. The vendor's share of it is taken back: removed from what's still owed, or deducted from the next payout if already paid."""
    try:
        import backend.vendor_ops as O
    except ModuleNotFoundError:
        import vendor_ops as O
    x = await db.lead_extras.find_one({"id": xid}, {"_id": 0})
    if not x or x["status"] != "paid":
        raise HTTPException(409, "Only a paid extra can be refunded")
    order = await db.orders.find_one({"id": x.get("order_id")})
    if not order or order.get("status") != "PAID" or not order.get("razorpay_payment_id"):
        raise HTTPException(400, "Payment is not captured")
    claimed = await db.lead_extras.update_one({"id": xid, "status": "paid"}, {"$set": {"status": "refunding"}})
    if not claimed.modified_count:
        raise HTTPException(409, "Already being refunded")
    try:
        r = await O.refund_fn(order["razorpay_payment_id"], int(round(float(order["amount"]) * 100)), "lx_" + xid[:30])
    except Exception as e:  # noqa: BLE001
        await db.lead_extras.update_one({"id": xid}, {"$set": {"status": "paid"}})
        raise HTTPException(502, f"Refund failed: {e}")
    await db.lead_extras.update_one({"id": xid}, {"$set": {"status": "refunded", "refund": {"id": r.get("id"), "reason": body.reason.strip(), "at": now_iso(), "by": admin["id"]}}, "$push": {"history": {"at": now_iso(), "event": "refunded"}}})
    await db.orders.update_one({"id": order["id"]}, {"$set": {"refund_id": r.get("id"), "refunded_at": now_iso()}})
    lead = await db.vendor_leads.find_one({"id": x["lead_id"]}) or {}
    await db.vendor_leads.update_one({"id": x["lead_id"]}, {"$inc": {"extras_vendor_inr": -x["amount_inr"], "extras_paid_inr": -float(order["amount"])}})
    if lead.get("payout"):      # already paid out to the vendor: recover their share next time
        await db.vendor_adjustments.insert_one({"id": uid(), "vendor_id": x["vendor_id"], "amount_inr": -float(x["amount_inr"]), "kind": "extra_refund", "lead_id": x["lead_id"], "status": "open",
                                                "reason": f"Refunded extra work on a job already paid: {x['title']}", "created_at": now_iso(), "created_by": admin["id"]})
    await V.log_event(x["request_id"], "admin", "extra_refund", f"Extra work refunded: {x['title']} (₹{float(order['amount']):,.0f})", x["lead_id"], customer_visible=True)
    await notify(x["user_id"], "payment", "Extra work refunded", f"₹{float(order['amount']):,.0f} is being refunded to your original payment method.", "/te-requests")
    await audit(admin, "lead_extra_refund", "lead_extra", xid, {"reason": body.reason})
    return {"ok": True}
