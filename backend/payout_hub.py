"""One place to manage everything TezHelp pays out: vendors and part-time partners.
A payout moves through: due -> processing (money is being sent; the payee is told) -> paid (with a reference; the payee is told) or failed (the amounts go back to due).
A payee can also be put on hold, which blocks new payouts and tells them why. The payee sees all of this under Earnings in their app."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    import backend.vendor_money as VM
    import backend.partner_pay as PP
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    import vendor_money as VM
    import partner_pay as PP

hub_router = APIRouter(prefix="/api")
Kind = Literal["vendor", "partner"]


async def _payee(kind: str, pid: str) -> dict:
    q = {"id": pid, "role": "partner"}
    u = await db.users.find_one(q)
    ok = u and ((kind == "vendor" and (u.get("partner") or {}).get("type") == "vendor") or (kind == "partner" and PP.is_human(u)))
    if not ok:
        raise HTTPException(404, "Payee not found")
    return u


def _name(u: dict) -> str:
    return ((u.get("partner") or {}).get("vendor") or {}).get("business_name") or u["name"]


@hub_router.get("/admin/payouts/hub")
async def hub(admin: dict = Depends(admin_only)):
    rows = []
    async for u in db.users.find({"role": "partner", "partner.type": "vendor"}, {"_id": 0, "pin_hash": 0}):
        lg = await VM.ledger(u["id"])
        pend = await db.vendor_payouts.find({"vendor_id": u["id"], "status": "processing"}, {"_id": 0}).to_list(10)
        last = await db.vendor_payouts.find({"vendor_id": u["id"], "status": {"$ne": "failed"}}, {"_id": 0, "paid_at": 1}).sort("paid_at", -1).to_list(1)
        if not (lg["jobs"] or lg["adjustments"] or pend or last):
            continue
        s = lg["sums"]
        proc = sum(p["amount_inr"] for p in pend)
        rows.append({"kind": "vendor", "id": u["id"], "name": _name(u), "mobile": u["mobile"], "due": max(0.0, lg["net_due_inr"]), "jobs_due": lg["due_jobs"], "coming": VM._r(s["upcoming"] + s["in_progress"] + s["awaiting_customer"] + s["hold_redo"] + s["hold_refund"]),
                     "processing": VM._r(proc), "processing_ids": [p["id"] for p in pend], "paid_total": VM._r(s["paid"] - proc), "hold": ((u.get("partner") or {}).get("payout_hold") or {}).get("reason"),
                     "last_paid_at": next((x["paid_at"] for x in last if x.get("paid_at")), None)})
    async for u in db.users.find({"role": "partner", "partner.engagement": {"$in": ["part_time", "full_time"]}, "partner.type": {"$nin": ["vendor", "crew"]}}, {"_id": 0, "pin_hash": 0}):
        lg = await PP.ledger(u["id"])
        if PP.is_full_time(u) and not (lg["jobs"] or lg["adjustments"] or lg["payouts"]):
            continue
        pend = [p for p in lg["payouts"] if p["status"] == "processing"]
        last = next((p["paid_at"] for p in lg["payouts"] if p.get("paid_at")), None)
        rows.append({"kind": "partner", "id": u["id"], "name": u["name"], "mobile": u["mobile"], "due": max(0.0, lg["due"]), "jobs_due": sum(1 for j in lg["jobs"] if j["state"] == "due"), "coming": 0.0,
                     "processing": round(sum(p["amount"] for p in pend), 2), "processing_ids": [p["id"] for p in pend], "paid_total": lg["paid_total"], "hold": lg["on_hold"], "last_paid_at": last})
    for r in rows:
        r["status"] = "on_hold" if r["hold"] else "processing" if r["processing"] else "due" if r["due"] > 0 else "clear"
    rows.sort(key=lambda r: ({"on_hold": 0, "processing": 1, "due": 2, "clear": 3}[r["status"]], -r["due"]))
    return {"payees": rows, "totals": {"vendor_due": round(sum(r["due"] for r in rows if r["kind"] == "vendor"), 2), "partner_due": round(sum(r["due"] for r in rows if r["kind"] == "partner"), 2),
                                       "processing": round(sum(r["processing"] for r in rows), 2), "on_hold": sum(1 for r in rows if r["hold"]), "paid_total": round(sum(r["paid_total"] for r in rows), 2)}}


@hub_router.get("/admin/payouts/{kind}/{pid}")
async def detail(kind: Kind, pid: str, admin: dict = Depends(admin_only)):
    u = await _payee(kind, pid)
    if kind == "vendor":
        lg = await VM.ledger(pid)
        history = await db.vendor_payouts.find({"vendor_id": pid}, {"_id": 0}).sort("started_at", -1).to_list(100)
        for h in history:
            h["status"] = h.get("status") or "paid"
            h["amount"] = h["amount_inr"]
        processing = {h["id"] for h in history if h["status"] == "processing"}
        jobs = [{"id": j["lead_id"], "title": j["title"], "state": "processing" if j.get("payout_id") in processing else j["state"], "amount": j["amount_inr"], "ready_at": j["ready_at"], "code": j["booking_code"]} for j in lg["jobs"]]
        adj = [{"id": a["id"], "amount": a["amount_inr"], "reason": a["reason"]} for a in lg["adjustments"]]
        due = lg["net_due_inr"]
    else:
        lg = await PP.ledger(pid)
        history = lg["payouts"]
        jobs = [{"id": j["booking_id"], "title": f"{j['service_name']} · {j['date']}", "state": j["state"], "amount": j["amount"], "code": j["code"]} for j in lg["jobs"]]
        adj = [{"id": a["id"], "amount": a["amount"], "reason": a["reason"]} for a in lg["adjustments"]]
        due = lg["due"]
    return {"kind": kind, "id": pid, "name": _name(u), "mobile": u["mobile"], "due": max(0.0, due), "jobs": jobs, "adjustments": adj, "history": history, "hold": ((u.get("partner") or {}).get("payout_hold") or {}).get("reason")}


class PaidIn(BaseModel):
    reference: str = Field(min_length=3, max_length=60)


async def _payout(kind: str, payout_id: str) -> dict:
    col = db.vendor_payouts if kind == "vendor" else db.partner_payouts
    p = await col.find_one({"id": payout_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Payout not found")
    return p


@hub_router.post("/admin/payouts/{kind}/{payout_id}/paid")
async def mark_paid(kind: Kind, payout_id: str, body: PaidIn, admin: dict = Depends(admin_only)):
    p = await _payout(kind, payout_id)
    col, who, amt = (db.vendor_payouts, p.get("vendor_id"), p.get("amount_inr")) if kind == "vendor" else (db.partner_payouts, p.get("partner_id"), p.get("amount"))
    res = await col.update_one({"id": payout_id, "status": "processing"}, {"$set": {"status": "paid", "reference": body.reference.strip(), "paid_at": now_iso(), "paid_by": admin.get("name") or "admin"}})
    if not res.modified_count:
        raise HTTPException(409, "This payout is not waiting to be marked paid")
    if kind == "partner":
        await db.bookings.update_many({"partner_pay.payout_id": payout_id}, {"$set": {"partner_pay.paid_at": now_iso()}})
    await notify(who, "payment", "Payment sent", f"₹{amt:,.0f} has been paid via {p['method'].upper()}. Reference {body.reference.strip()}.", "/partner")
    await audit(admin, "payout_paid", kind, who, {"payout": payout_id, "amount": amt, "reference": body.reference})
    return {"ok": True}


class FailIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@hub_router.post("/admin/payouts/{kind}/{payout_id}/fail")
async def mark_failed(kind: Kind, payout_id: str, body: FailIn, admin: dict = Depends(admin_only)):
    """The transfer didn't go through. The jobs and adjustments return to due so it can be started again."""
    p = await _payout(kind, payout_id)
    col = db.vendor_payouts if kind == "vendor" else db.partner_payouts
    res = await col.update_one({"id": payout_id, "status": "processing"}, {"$set": {"status": "failed", "failed_reason": body.reason.strip(), "failed_at": now_iso()}})
    if not res.modified_count:
        raise HTTPException(409, "Only a payout that is still processing can be marked failed")
    if kind == "vendor":
        await VM._rollback(payout_id, [j["lead_id"] for j in p.get("jobs", [])], [a["id"] for a in p.get("adjustments", [])])
        who, amt = p["vendor_id"], p["amount_inr"]
    else:
        await db.bookings.update_many({"partner_pay.payout_id": payout_id}, {"$set": {"partner_pay.paid": False}, "$unset": {"partner_pay.payout_id": "", "partner_pay.paid_at": ""}})
        await db.partner_adjustments.update_many({"payout_id": payout_id}, {"$set": {"status": "open"}, "$unset": {"payout_id": ""}})
        who, amt = p["partner_id"], p["amount"]
    await notify(who, "payment", "Payment couldn't be completed", f"The ₹{amt:,.0f} payment didn't go through ({body.reason.strip()}). It stays due and TezHelp will try again.", "/partner")
    await audit(admin, "payout_failed", kind, who, {"payout": payout_id, "reason": body.reason})
    return {"ok": True}


class HoldIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@hub_router.post("/admin/payouts/{kind}/{pid}/hold")
async def hold(kind: Kind, pid: str, body: HoldIn, admin: dict = Depends(admin_only)):
    await _payee(kind, pid)
    await db.users.update_one({"id": pid}, {"$set": {"partner.payout_hold": {"reason": body.reason.strip(), "at": now_iso(), "by": admin["id"]}}})
    await notify(pid, "payment", "Payments on hold", f"Your payouts are on hold: {body.reason.strip()}. Please contact TezHelp.", "/partner")
    await audit(admin, "payout_hold", kind, pid, {"reason": body.reason})
    return {"ok": True}


@hub_router.post("/admin/payouts/{kind}/{pid}/release")
async def release(kind: Kind, pid: str, admin: dict = Depends(admin_only)):
    await _payee(kind, pid)
    await db.users.update_one({"id": pid}, {"$unset": {"partner.payout_hold": ""}})
    await notify(pid, "payment", "Payments resumed", "The hold on your payouts has been lifted.", "/partner")
    await audit(admin, "payout_release", kind, pid, {})
    return {"ok": True}
