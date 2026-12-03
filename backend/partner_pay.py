"""Pay for human partners. Full-time partners are on a monthly salary, so nothing here applies to them.
Part-time partners are paid per completed job: a default rate, with an optional rate per service category. The rate is copied onto the job when it is
completed, so changing a rate later never changes what was already earned. Admin records each payout with a reference, like vendor payouts."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only

pay_router = APIRouter(prefix="/api")


def is_part_time(u: dict) -> bool:
    pp = u.get("partner") or {}
    return pp.get("type", "human") == "human" and pp.get("engagement") == "part_time"


def rate_for(u: dict, category: Optional[str]) -> tuple[float, str]:
    pay = (u.get("partner") or {}).get("pay") or {}
    by = pay.get("by_category") or {}
    if category and float(by.get(category) or 0) > 0:
        return float(by[category]), "category"
    return float(pay.get("per_job") or 0), "default"


def clean_pay(per_job: float, by_category: dict, categories: list) -> dict:
    """Only rates for categories the partner actually covers, and only positive ones."""
    return {"per_job": round(float(per_job or 0), 2), "by_category": {c: round(float(v), 2) for c, v in (by_category or {}).items() if c in categories and float(v or 0) > 0}}


async def record_job_pay(b: dict, partner: dict) -> None:
    """Called when a partner completes a job. Part-time only, once per job."""
    if not is_part_time(partner) or b.get("partner_pay"):
        return
    svc = await db.services.find_one({"id": b.get("service_id")}, {"category": 1}) or {}
    amount, source = rate_for(partner, svc.get("category"))
    if amount <= 0:
        return
    await db.bookings.update_one({"id": b["id"], "partner_pay": {"$exists": False}}, {"$set": {"partner_pay": {"amount": amount, "source": source, "partner_id": partner["id"], "at": now_iso(), "paid": False}}})


def _row(b: dict) -> dict:
    p = b["partner_pay"]
    return {"booking_id": b["id"], "code": b.get("code"), "service_name": b.get("service_name"), "date": b.get("date"), "amount": p["amount"], "paid": bool(p.get("paid")),
            "paid_at": p.get("paid_at"), "payout_id": p.get("payout_id"), "adjusted": bool(p.get("note"))}


async def ledger(pid: str) -> dict:
    jobs = [b async for b in db.bookings.find({"partner_pay.partner_id": pid}, {"_id": 0, "id": 1, "code": 1, "service_name": 1, "date": 1, "partner_pay": 1}).sort("date", -1)]
    rows = [_row(b) for b in jobs]
    adj = await db.partner_adjustments.find({"partner_id": pid, "status": "open"}, {"_id": 0}).sort("created_at", 1).to_list(50)
    due = round(sum(r["amount"] for r in rows if not r["paid"]) + sum(a["amount"] for a in adj), 2)
    month = today_ist().strftime("%Y-%m")
    return {"jobs": rows, "adjustments": adj, "due": due, "earned_total": round(sum(r["amount"] for r in rows), 2),
            "earned_month": round(sum(r["amount"] for r in rows if (r["date"] or "").startswith(month)), 2), "paid_total": round(sum(r["amount"] for r in rows if r["paid"]), 2),
            "payouts": await db.partner_payouts.find({"partner_id": pid}, {"_id": 0}).sort("paid_at", -1).to_list(50)}


@pay_router.get("/partner/earnings")
async def my_earnings(user: dict = Depends(partner_only)):
    if not is_part_time(user):
        raise HTTPException(404, "Earnings are only shown to part-time partners")
    return await ledger(user["id"])


@pay_router.get("/admin/partners/{pid}/earnings")
async def admin_earnings(pid: str, admin: dict = Depends(admin_only)):
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u or not is_part_time(u):
        raise HTTPException(404, "Not a part-time partner")
    return await ledger(pid)


@pay_router.get("/admin/partner-payouts")
async def overview(admin: dict = Depends(admin_only)):
    """Everyone part-time with what's due to them right now."""
    out = []
    async for u in db.users.find({"role": "partner", "partner.engagement": "part_time", "partner.type": {"$nin": ["vendor", "crew"]}}, {"_id": 0, "pin_hash": 0}):
        lg = await ledger(u["id"])
        out.append({"id": u["id"], "name": u["name"], "mobile": u["mobile"], "status": u.get("status"), "due": lg["due"], "jobs_unpaid": sum(1 for j in lg["jobs"] if not j["paid"]), "earned_month": lg["earned_month"], "paid_total": lg["paid_total"]})
    out.sort(key=lambda x: -x["due"])
    return {"partners": out, "due_total": round(sum(x["due"] for x in out), 2)}


class PayoutIn(BaseModel):
    method: str = Field(pattern="^(upi|bank|cash)$")
    reference: str = Field(min_length=3, max_length=60)
    note: str = Field(default="", max_length=200)


@pay_router.post("/admin/partners/{pid}/payouts")
async def pay_out(pid: str, body: PayoutIn, admin: dict = Depends(admin_only)):
    """Pays everything due: all completed unpaid jobs plus open adjustments. The job flip claims each job once, so repeating the call pays nothing twice."""
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u or not is_part_time(u):
        raise HTTPException(404, "Not a part-time partner")
    pid_ = uid()
    jobs = [b async for b in db.bookings.find({"partner_pay.partner_id": pid, "partner_pay.paid": False}, {"_id": 0, "id": 1, "partner_pay": 1})]
    claimed, total = [], 0.0
    for b in jobs:
        res = await db.bookings.update_one({"id": b["id"], "partner_pay.paid": False}, {"$set": {"partner_pay.paid": True, "partner_pay.paid_at": now_iso(), "partner_pay.payout_id": pid_}})
        if res.modified_count:
            claimed.append(b["id"])
            total += b["partner_pay"]["amount"]
    adj_ids = []
    async for a in db.partner_adjustments.find({"partner_id": pid, "status": "open"}):
        r = await db.partner_adjustments.update_one({"id": a["id"], "status": "open"}, {"$set": {"status": "settled", "payout_id": pid_}})
        if r.modified_count:
            adj_ids.append(a["id"])
            total += a["amount"]
    if not claimed and not adj_ids:
        raise HTTPException(409, "Nothing is due to this partner")
    total = round(total, 2)
    await db.partner_payouts.insert_one({"id": pid_, "partner_id": pid, "amount": total, "method": body.method, "reference": body.reference.strip(), "note": body.note.strip(), "jobs": claimed,
                                         "adjustments": adj_ids, "paid_at": now_iso(), "by": admin["id"]})
    await notify(pid, "payment", "Payment sent", f"₹{total:,.0f} for {len(claimed)} job(s) via {body.method.upper()}, ref {body.reference.strip()}.", "/partner")
    await audit(admin, "partner_payout", "user", pid, {"amount": total, "jobs": len(claimed)})
    return {"ok": True, "amount": total, "jobs": len(claimed), "payout_id": pid_}


class AdjustIn(BaseModel):
    amount: float = Field(ge=-100000, le=100000)
    reason: str = Field(min_length=3, max_length=200)


@pay_router.post("/admin/partners/{pid}/adjustments")
async def add_adjustment(pid: str, body: AdjustIn, admin: dict = Depends(admin_only)):
    """A bonus (positive) or deduction (negative) added to the next payout."""
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u or not is_part_time(u) or body.amount == 0:
        raise HTTPException(400, "Choose a part-time partner and a non-zero amount")
    await db.partner_adjustments.insert_one({"id": uid(), "partner_id": pid, "amount": round(body.amount, 2), "reason": body.reason.strip(), "status": "open", "created_at": now_iso(), "created_by": admin["id"]})
    await audit(admin, "partner_adjustment", "user", pid, {"amount": body.amount})
    return {"ok": True}
