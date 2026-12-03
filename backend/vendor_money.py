"""What TezHelp owes vendors, and a record of what it has paid them.

How the money works
  * The customer pays TezHelp the full price. The vendor is owed their own quote; TezHelp keeps the difference (the margin).
  * A vendor is owed money only for a CONFIRMED job. It becomes payable once the customer's 24 hour re-do window has passed.
  * A job with a refund waiting is on hold. A partly refunded job pays the vendor their share of what the customer kept paying.
  * Payment to the vendor happens outside the app (bank / UPI). An admin records it here with the reference. The app never moves money.
  * Marking a payout paid is idempotent and claims each job atomically, so no job is ever paid twice.
  * If a refund is approved after the vendor was already paid, a negative adjustment is created so the next payout recovers it.
  * Admins can add other adjustments (a bonus, a penalty, a correction) with a reason. Open adjustments are settled in the next payout.
"""
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    import backend.vendors as V
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    import vendors as V

money_router = APIRouter(prefix="/api")
METHODS = ("upi", "bank", "cash", "other")
FINISHED = ("confirmed",)
OPEN_STATES = ("won", "started", "work_done", "redo_requested")


def _r(x: float) -> float:
    return round(float(x), 2)


def payable_inr(lead: dict) -> float:
    """The vendor's share, reduced if the customer was partly refunded. Zero when there is no TezHelp-collected payment."""
    pay = lead.get("payment") or {}
    paid = float(pay.get("amount") or 0)
    quote = float(pay.get("quote_inr") or 0)
    if paid <= 0 or quote <= 0:
        return 0.0
    rf = lead.get("refund") or {}
    refunded = float(rf.get("amount_inr") or 0) if rf.get("status") == "refunded" else 0.0
    return _r(quote * max(0.0, paid - refunded) / paid + float(lead.get("extras_vendor_inr") or 0))      # approved and paid extra work is the vendor's too


def job_state(lead: dict, now) -> tuple[str, Optional[str]]:
    """(state, payable_from). States: upcoming, in_progress, awaiting_customer, hold_refund, hold_redo, due, paid, not_payable."""
    st = lead["status"]
    if not (lead.get("payment") or {}).get("quote_inr"):
        return "not_payable", None
    if st == "won":
        return "upcoming", None
    if st in ("started", "redo_requested"):
        return "in_progress", None
    if st == "work_done":
        return "awaiting_customer", None
    if st != "confirmed":
        return "not_payable", None
    if lead.get("payout"):
        return "paid", None
    if (lead.get("refund") or {}).get("status") in ("pending", "processing"):
        return "hold_refund", None
    done = V._parse(lead.get("done_at"))
    ready = (done + timedelta(hours=V.REDO_HOURS)) if done else None
    if ready and now < ready:
        return "hold_redo", V._iso(ready)
    return "due", None


async def _title(lead: dict) -> str:
    r = await db.te_requests.find_one({"_id": lead["request_id"]}, {"category": 1, "description": 1}) or {}
    return f"{(r.get('category') or 'Job').replace('_', ' ').title()}: {(r.get('description') or '')[:50]}"


async def ledger(vendor_id: str, now=None) -> dict:
    now = now or V._now()
    jobs = []
    async for l in db.vendor_leads.find({"vendor_id": vendor_id, "payment": {"$ne": None}}, {"_id": 0}):
        state, ready = job_state(l, now)
        if state == "not_payable":
            continue
        jobs.append({"lead_id": l["id"], "request_id": l["request_id"], "title": await _title(l), "state": state, "ready_at": ready, "booking_code": l.get("booking_code"),
                     "amount_inr": payable_inr(l), "quote_inr": float((l.get("payment") or {}).get("quote_inr") or 0), "customer_paid_inr": float((l.get("payment") or {}).get("amount") or 0),
                     "paid_on": (l.get("payout") or {}).get("at"), "payout_id": (l.get("payout") or {}).get("id"), "at": l.get("done_at") or (l.get("payment") or {}).get("paid_at")})
    jobs.sort(key=lambda j: j["at"] or "", reverse=True)
    adj = await db.vendor_adjustments.find({"vendor_id": vendor_id, "status": "open"}, {"_id": 0}).sort("created_at", 1).to_list(100)
    due = _r(sum(j["amount_inr"] for j in jobs if j["state"] == "due"))
    adj_total = _r(sum(a["amount_inr"] for a in adj))
    sums = {s: _r(sum(j["amount_inr"] for j in jobs if j["state"] == s)) for s in ("upcoming", "in_progress", "awaiting_customer", "hold_refund", "hold_redo", "due", "paid")}
    return {"jobs": jobs, "adjustments": adj, "due_inr": due, "adjustments_inr": adj_total, "net_due_inr": _r(due + adj_total),
            "due_jobs": sum(1 for j in jobs if j["state"] == "due"), "sums": sums}


async def clawback(lead: dict, refunded_inr: float) -> None:
    """A refund was approved for a job the vendor has already been paid for: take their share back from the next payout."""
    pay = lead.get("payment") or {}
    if not lead.get("payout") or not pay.get("amount"):
        return
    if await db.vendor_adjustments.find_one({"kind": "clawback", "lead_id": lead["id"]}):
        return
    share = _r(float(pay.get("quote_inr") or 0) * min(float(refunded_inr), float(pay["amount"])) / float(pay["amount"]))
    if share <= 0:
        return
    await db.vendor_adjustments.insert_one({"id": uid(), "vendor_id": lead["vendor_id"], "amount_inr": -share, "kind": "clawback", "lead_id": lead["id"], "status": "open",
                                            "reason": f"Customer refund of ₹{refunded_inr:,.0f} on a job already paid ({lead.get('booking_code') or lead['id'][:8]})", "created_at": now_iso(), "created_by": "system"})
    for a in await V._admins():
        await notify(a, "payment", "Vendor payout adjusted", f"A refund after payout left a ₹{share:,.0f} deduction on the vendor's next payout.", "/admin")


# ------------------------------------------------------------------ admin
async def _vendor_name(u: dict) -> str:
    return ((u.get("partner") or {}).get("vendor") or {}).get("business_name") or u.get("name", "")


@money_router.get("/admin/vendor-payouts")
async def payouts_overview(admin: dict = Depends(admin_only)):
    now = V._now()
    rows = []
    async for u in db.users.find({"role": "partner", "partner.type": "vendor"}, {"_id": 0, "pin_hash": 0}):
        lg = await ledger(u["id"], now)
        last = await db.vendor_payouts.find({"vendor_id": u["id"]}, {"_id": 0, "paid_at": 1}).sort("paid_at", -1).to_list(1)
        if not (lg["jobs"] or lg["adjustments"] or last):
            continue
        rows.append({"vendor_id": u["id"], "business_name": await _vendor_name(u), "mobile": u["mobile"], "due_inr": lg["due_inr"], "due_jobs": lg["due_jobs"],
                     "adjustments_inr": lg["adjustments_inr"], "net_due_inr": lg["net_due_inr"], "hold_inr": _r(lg["sums"]["hold_refund"] + lg["sums"]["hold_redo"]),
                     "upcoming_inr": _r(lg["sums"]["upcoming"] + lg["sums"]["in_progress"] + lg["sums"]["awaiting_customer"]), "paid_inr": lg["sums"]["paid"],
                     "last_paid_at": last[0]["paid_at"] if last else None})
    rows.sort(key=lambda r: (-r["net_due_inr"], r["business_name"].lower()))
    return {"vendors": rows, "total_due_inr": _r(sum(r["net_due_inr"] for r in rows if r["net_due_inr"] > 0))}


@money_router.get("/admin/vendor-payouts/vendor/{vid}")
async def payouts_for_vendor(vid: str, admin: dict = Depends(admin_only)):
    u = await db.users.find_one({"id": vid, "role": "partner", "partner.type": "vendor"}, {"_id": 0, "pin_hash": 0})
    if not u:
        raise HTTPException(404, "Vendor not found")
    lg = await ledger(vid)
    history = await db.vendor_payouts.find({"vendor_id": vid}, {"_id": 0}).sort("paid_at", -1).to_list(100)
    v = (u.get("partner") or {}).get("vendor") or {}
    csv = "booking,job,amount_inr\n" + "".join(f'{j["booking_code"] or j["lead_id"][:8]},"{j["title"].replace(chr(34), "")}",{j["amount_inr"]:.2f}\n' for j in lg["jobs"] if j["state"] == "due")
    return {"vendor": {"id": vid, "business_name": await _vendor_name(u), "mobile": u["mobile"], "pan_no": v.get("pan_no", ""), "gst_no": v.get("gst_no", "")}, **lg, "history": history, "csv": csv}


class PayoutIn(BaseModel):
    vendor_id: str
    reference: str = Field(default="", max_length=60)         # needed to mark it paid; a payout can start without one and be completed later
    status: str = Field(default="paid", pattern="^(paid|processing)$")
    method: str
    note: str = Field(default="", max_length=200)
    idempotency_key: str = Field(min_length=8, max_length=64)


async def _rollback(pid: str, lead_ids: list, adj_ids: list) -> None:
    for lid in lead_ids:
        await db.vendor_leads.update_one({"id": lid, "payout.id": pid}, {"$unset": {"payout": ""}})
    for aid in adj_ids:
        await db.vendor_adjustments.update_one({"id": aid, "payout_id": pid}, {"$set": {"status": "open"}, "$unset": {"payout_id": ""}})


@money_router.post("/admin/vendor-payouts")
async def mark_paid(body: PayoutIn, admin: dict = Depends(admin_only)):
    """Record that the admin paid a vendor outside the app. Covers everything due right now plus open adjustments."""
    if body.method not in METHODS:
        raise HTTPException(400, "Choose how you paid: UPI, bank, cash or other")
    if body.status == "paid" and len(body.reference.strip()) < 3:
        raise HTTPException(400, "Enter the payment reference (UTR or receipt number)")
    u = await db.users.find_one({"id": body.vendor_id, "role": "partner", "partner.type": "vendor"})
    if not u:
        raise HTTPException(404, "Vendor not found")
    if (u.get("partner") or {}).get("payout_hold"):
        raise HTTPException(409, "Payouts to this vendor are on hold: " + u["partner"]["payout_hold"].get("reason", ""))
    same = await db.vendor_payouts.find_one({"vendor_id": body.vendor_id, "idempotency_key": body.idempotency_key}, {"_id": 0})
    if same:
        return {**same, "repeat": True}
    lg = await ledger(body.vendor_id)
    pid, now = uid(), now_iso()
    claimed_jobs, claimed_adj, total = [], [], 0.0
    for j in [x for x in lg["jobs"] if x["state"] == "due"]:
        r = await db.vendor_leads.update_one({"id": j["lead_id"], "status": "confirmed", "payout": {"$exists": False}}, {"$set": {"payout": {"id": pid, "amount_inr": j["amount_inr"], "at": now}}})
        if r.modified_count:
            claimed_jobs.append(j)
            total += j["amount_inr"]
    for a in lg["adjustments"]:
        r = await db.vendor_adjustments.update_one({"id": a["id"], "status": "open"}, {"$set": {"status": "settled", "payout_id": pid}})
        if r.modified_count:
            claimed_adj.append(a)
            total += a["amount_inr"]
    if not claimed_jobs or total <= 0:
        await _rollback(pid, [j["lead_id"] for j in claimed_jobs], [a["id"] for a in claimed_adj])
        again = await db.vendor_payouts.find_one({"vendor_id": body.vendor_id, "idempotency_key": body.idempotency_key}, {"_id": 0})
        if again:                                                    # a double click that raced us
            return {**again, "repeat": True}
        raise HTTPException(409, "Nothing is due to pay this vendor right now" if not claimed_jobs else "The adjustments outweigh what's due, so there's nothing to pay yet")
    doc = {"id": pid, "vendor_id": body.vendor_id, "business_name": await _vendor_name(u), "amount_inr": _r(total), "jobs": [{"lead_id": j["lead_id"], "title": j["title"], "amount_inr": j["amount_inr"]} for j in claimed_jobs],
           "adjustments": [{"id": a["id"], "amount_inr": a["amount_inr"], "reason": a["reason"]} for a in claimed_adj], "method": body.method, "reference": body.reference.strip(),
           "note": body.note.strip(), "idempotency_key": body.idempotency_key, "status": body.status, "started_at": now, "paid_at": now if body.status == "paid" else None, "paid_by": admin.get("name") or "admin"}
    try:
        await db.vendor_payouts.insert_one(dict(doc))
    except Exception:  # noqa: BLE001  (a unique index caught a double click)
        await _rollback(pid, [j["lead_id"] for j in claimed_jobs], [a["id"] for a in claimed_adj])
        again = await db.vendor_payouts.find_one({"vendor_id": body.vendor_id, "idempotency_key": body.idempotency_key}, {"_id": 0})
        if again:
            return {**again, "repeat": True}
        raise
    if body.status == "paid":
        await notify(body.vendor_id, "payment", "Payment sent", f"₹{doc['amount_inr']:,.0f} for {len(claimed_jobs)} job(s). Reference {doc['reference']}.", "/partner")
    else:
        await notify(body.vendor_id, "payment", "Payment being processed", f"₹{doc['amount_inr']:,.0f} for {len(claimed_jobs)} job(s) is being sent by {body.method.upper()}. You'll be told when it's done.", "/partner")
    await audit(admin, "vendor_payout", "vendor", body.vendor_id, {"amount": doc["amount_inr"], "reference": doc["reference"], "jobs": len(claimed_jobs)})
    return doc


class AdjustIn(BaseModel):
    vendor_id: str
    amount_inr: float = Field(ge=-500000, le=500000)
    reason: str = Field(min_length=5, max_length=200)
    lead_id: str = ""


@money_router.post("/admin/vendor-adjustments")
async def add_adjustment(body: AdjustIn, admin: dict = Depends(admin_only)):
    if not body.amount_inr:
        raise HTTPException(400, "Enter an amount (negative to deduct)")
    if not await db.users.find_one({"id": body.vendor_id, "role": "partner", "partner.type": "vendor"}):
        raise HTTPException(404, "Vendor not found")
    a = {"id": uid(), "vendor_id": body.vendor_id, "amount_inr": _r(body.amount_inr), "kind": "manual", "lead_id": body.lead_id, "status": "open",
         "reason": body.reason.strip(), "created_at": now_iso(), "created_by": admin.get("name") or "admin"}
    await db.vendor_adjustments.insert_one(dict(a))
    await audit(admin, "vendor_adjustment", "vendor", body.vendor_id, {"amount": a["amount_inr"], "reason": a["reason"]})
    return a


@money_router.delete("/admin/vendor-adjustments/{aid}")
async def remove_adjustment(aid: str, admin: dict = Depends(admin_only)):
    r = await db.vendor_adjustments.delete_one({"id": aid, "status": "open"})
    if not r.deleted_count:
        raise HTTPException(409, "That adjustment was already settled or doesn't exist")
    await audit(admin, "vendor_adjustment_removed", "vendor_adjustment", aid, {})
    return {"ok": True}


# ------------------------------------------------------------------ the vendor's own view
@money_router.get("/vendor/earnings")
async def my_earnings(user: dict = Depends(V.vendor_only)):
    """The vendor sees their own price and payments. Never the customer's price or TezHelp's margin."""
    lg = await ledger(user["id"])
    history = await db.vendor_payouts.find({"vendor_id": user["id"], "status": {"$ne": "failed"}}, {"_id": 0, "id": 1, "amount_inr": 1, "method": 1, "reference": 1, "paid_at": 1, "started_at": 1, "status": 1, "jobs": 1}).sort("started_at", -1).to_list(50)
    for h in history:
        h["status"] = h.get("status") or "paid"
    processing = {h["id"] for h in history if h["status"] == "processing"}
    jobs = [{k: j[k] for k in ("lead_id", "title", "state", "ready_at", "amount_inr", "paid_on", "booking_code")} | ({"state": "processing"} if j.get("payout_id") in processing else {}) for j in lg["jobs"]]
    s = lg["sums"]
    return {"due_inr": lg["net_due_inr"], "coming_inr": _r(s["upcoming"] + s["in_progress"] + s["awaiting_customer"] + s["hold_refund"] + s["hold_redo"]), "paid_inr": _r(s["paid"] - sum(h["amount_inr"] for h in history if h["status"] == "processing")), "jobs": jobs, "payouts": history,
            "adjustments": [{"amount_inr": a["amount_inr"], "reason": a["reason"]} for a in lg["adjustments"]],
            "processing_inr": _r(sum(h["amount_inr"] for h in history if h["status"] == "processing")), "on_hold": ((user.get("partner") or {}).get("payout_hold") or {}).get("reason")}
