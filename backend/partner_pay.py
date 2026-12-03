"""Pay for human partners. Full-time partners are on a monthly salary and, on top of it, earn an incentive per unit on each completed job
(for example 3 bathrooms at ₹50 a unit = ₹150): the admin sets the rate on the service, it is copied onto the booking, and it is paid out here like job pay.
Part-time partners are paid per completed job. Pay can be set per service as a rate per visit plus a rate per unit (a bathroom, a room), which wins over a
rate per service category, which wins over the default rate per job. The rate is copied onto the job when it is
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


def is_human(u: dict) -> bool:
    """Part-time and full-time human partners: the ones who can have money due to them here. Vendors and crew are paid elsewhere."""
    pp = u.get("partner") or {}
    return pp.get("type", "human") == "human" and pp.get("engagement") in ("part_time", "full_time")


def is_full_time(u: dict) -> bool:
    pp = u.get("partner") or {}
    return pp.get("type", "human") == "human" and pp.get("engagement", "full_time") == "full_time"


def job_units(b: dict) -> int:
    """Units actually worked: the service line and any extra units, not add-ons or fees. A membership-covered visit counts too."""
    return sum(int(l.get("qty") or 0) for l in (b.get("lines") or []) if l.get("kind") in ("service", "extra_units"))


def rate_for(u: dict, category: Optional[str], service_id: Optional[str] = None, units: int = 1) -> tuple[float, str, dict]:
    """What a part-time partner earns for one job: the service's own rates (per visit + per unit x units), else the category rate, else the default."""
    pay = (u.get("partner") or {}).get("pay") or {}
    sv = (pay.get("by_service") or {}).get(service_id or "")
    if sv and (float(sv.get("per_visit") or 0) > 0 or float(sv.get("per_unit") or 0) > 0):
        per_visit, per_unit = float(sv.get("per_visit") or 0), float(sv.get("per_unit") or 0)
        return round(per_visit + per_unit * max(1, units), 2), "service", {"per_visit": per_visit, "per_unit": per_unit, "units": max(1, units)}
    by = pay.get("by_category") or {}
    if category and float(by.get(category) or 0) > 0:
        return float(by[category]), "category", {}
    return float(pay.get("per_job") or 0), "default", {}


def clean_pay(per_job: float, by_category: dict, categories: list, by_service: Optional[dict] = None, service_ids: Optional[set] = None) -> dict:
    """Only rates for categories the partner actually covers, and only positive ones. Service rates keep only services that exist (when given) and non-zero rates."""
    out = {"per_job": round(float(per_job or 0), 2), "by_category": {c: round(float(v), 2) for c, v in (by_category or {}).items() if c in categories and float(v or 0) > 0}}
    svc = {}
    for sid, r in (by_service or {}).items():
        r = r if isinstance(r, dict) else r.model_dump()
        pv, pu = round(float(r.get("per_visit") or 0), 2), round(float(r.get("per_unit") or 0), 2)
        if (pv > 0 or pu > 0) and (service_ids is None or sid in service_ids):
            svc[sid] = {"per_visit": pv, "per_unit": pu}
    out["by_service"] = svc
    return out


async def compute_pay(b: dict, partner: dict) -> Optional[dict]:
    """What this partner earns for this booking under the admin's rates: part-time by service (per visit + per unit x units), category or default rate;
    full-time by the service's per-unit incentive. None when they earn nothing here."""
    if is_part_time(partner):
        svc = await db.services.find_one({"id": b.get("service_id")}, {"category": 1}) or {}
        amount, source, extra = rate_for(partner, svc.get("category"), b.get("service_id"), job_units(b))
    elif is_full_time(partner):
        per_unit = b.get("incentive_per_unit")
        if per_unit is None:                                  # booked before the rate was copied onto bookings
            per_unit = ((await db.services.find_one({"id": b.get("service_id")}, {"incentive_per_unit": 1})) or {}).get("incentive_per_unit")
        units = job_units(b)
        per_unit = float(per_unit or 0)
        amount, source, extra = round(per_unit * units, 2), "incentive", {"units": units, "per_unit": per_unit}
    else:
        return None
    return {"amount": amount, "source": source, "partner_id": partner["id"], **extra} if amount > 0 else None


async def plan_cost(b: dict, partner: Optional[dict]) -> None:
    """When a booking is given to a partner, record what their pay for it will be, so the booking shows its cost to TezHelp straight away.
    It is replaced if the booking moves to another partner and cleared if it is unassigned. Completing the job turns it into real pay."""
    if b.get("partner_pay"):                                   # already completed and earned: leave it alone
        return
    plan = await compute_pay(b, partner) if partner else None
    if plan:
        await db.bookings.update_one({"id": b["id"], "partner_pay": {"$exists": False}}, {"$set": {"partner_cost_plan": {**plan, "planned_at": now_iso()}}})
    else:
        await db.bookings.update_one({"id": b["id"], "partner_pay": {"$exists": False}}, {"$unset": {"partner_cost_plan": ""}})


async def record_job_pay(b: dict, partner: dict) -> None:
    """Called when a partner completes a job, once per job. The rate is copied onto the job so a later change never alters what was earned."""
    if b.get("partner_pay"):
        return
    p = await compute_pay(b, partner)
    if not p:
        return
    await db.bookings.update_one({"id": b["id"], "partner_pay": {"$exists": False}}, {"$set": {"partner_pay": {**p, "at": now_iso(), "paid": False}}, "$unset": {"partner_cost_plan": ""}})


def _row(b: dict, processing: set) -> dict:
    p = b["partner_pay"]
    claimed = bool(p.get("paid"))              # claimed into a payout, which may still be processing
    state = ("processing" if p.get("payout_id") in processing else "paid") if claimed else "due"
    return {"booking_id": b["id"], "code": b.get("code"), "service_name": b.get("service_name"), "date": b.get("date"), "amount": p["amount"], "paid": state == "paid", "state": state,
            "paid_at": p.get("paid_at"), "payout_id": p.get("payout_id"), "adjusted": bool(p.get("note")),
            "source": p.get("source"), "units": p.get("units"), "per_unit": p.get("per_unit"), "per_visit": p.get("per_visit")}


async def ledger(pid: str) -> dict:
    jobs = [b async for b in db.bookings.find({"partner_pay.partner_id": pid}, {"_id": 0, "id": 1, "code": 1, "service_name": 1, "date": 1, "partner_pay": 1}).sort("date", -1)]
    payouts = await db.partner_payouts.find({"partner_id": pid, "status": {"$ne": "failed"}}, {"_id": 0}).sort("started_at", -1).to_list(50)
    for x in payouts:
        x["status"] = x.get("status") or "paid"
    processing = {x["id"] for x in payouts if x["status"] == "processing"}
    rows = [_row(b, processing) for b in jobs]
    adj = await db.partner_adjustments.find({"partner_id": pid, "status": "open"}, {"_id": 0}).sort("created_at", 1).to_list(50)
    due = round(sum(r["amount"] for r in rows if r["state"] == "due") + sum(a["amount"] for a in adj), 2)
    hold = (((await db.users.find_one({"id": pid}, {"partner.payout_hold": 1})) or {}).get("partner") or {}).get("payout_hold")
    month = today_ist().strftime("%Y-%m")
    return {"jobs": rows, "adjustments": adj, "due": due, "earned_total": round(sum(r["amount"] for r in rows), 2),
            "earned_month": round(sum(r["amount"] for r in rows if (r["date"] or "").startswith(month)), 2), "paid_total": round(sum(r["amount"] for r in rows if r["state"] == "paid"), 2),
            "processing": round(sum(r["amount"] for r in rows if r["state"] == "processing"), 2), "on_hold": (hold or {}).get("reason"), "payouts": payouts}


@pay_router.get("/partner/earnings")
async def my_earnings(user: dict = Depends(partner_only)):
    if not is_human(user):
        raise HTTPException(404, "No earnings to show")
    return await ledger(user["id"])


@pay_router.get("/admin/partners/{pid}/earnings")
async def admin_earnings(pid: str, admin: dict = Depends(admin_only)):
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u or not is_human(u):
        raise HTTPException(404, "Not a TezHelp partner")
    return await ledger(pid)


@pay_router.get("/admin/partner-payouts")
async def overview(admin: dict = Depends(admin_only)):
    """Everyone part-time with what's due to them right now."""
    out = []
    async for u in db.users.find({"role": "partner", "partner.engagement": {"$in": ["part_time", "full_time"]}, "partner.type": {"$nin": ["vendor", "crew"]}}, {"_id": 0, "pin_hash": 0}):
        lg = await ledger(u["id"])
        if is_full_time(u) and not (lg["jobs"] or lg["adjustments"] or lg["payouts"]):       # salaried, and no incentive yet: nothing to list
            continue
        out.append({"id": u["id"], "name": u["name"], "mobile": u["mobile"], "status": u.get("status"), "due": lg["due"], "jobs_unpaid": sum(1 for j in lg["jobs"] if j["state"] == "due"), "earned_month": lg["earned_month"], "paid_total": lg["paid_total"]})
    out.sort(key=lambda x: -x["due"])
    return {"partners": out, "due_total": round(sum(x["due"] for x in out), 2)}


class PayoutIn(BaseModel):
    method: str = Field(pattern="^(upi|bank|cash)$")
    reference: str = Field(default="", max_length=60)
    status: str = Field(default="paid", pattern="^(paid|processing)$")
    note: str = Field(default="", max_length=200)


@pay_router.post("/admin/partners/{pid}/payouts")
async def pay_out(pid: str, body: PayoutIn, admin: dict = Depends(admin_only)):
    """Pays everything due: all completed unpaid jobs plus open adjustments. The job flip claims each job once, so repeating the call pays nothing twice."""
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u or not is_human(u):
        raise HTTPException(404, "Not a TezHelp partner")
    if body.status == "paid" and len(body.reference.strip()) < 3:
        raise HTTPException(400, "Enter the payment reference (UTR or receipt number)")
    if (u.get("partner") or {}).get("payout_hold"):
        raise HTTPException(409, "Payouts to this partner are on hold: " + u["partner"]["payout_hold"].get("reason", ""))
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
                                         "adjustments": adj_ids, "status": body.status, "started_at": now_iso(), "paid_at": now_iso() if body.status == "paid" else None, "by": admin["id"]})
    if body.status == "paid":
        await notify(pid, "payment", "Payment sent", f"₹{total:,.0f} for {len(claimed)} job(s) via {body.method.upper()}, ref {body.reference.strip()}.", "/partner")
    else:
        await notify(pid, "payment", "Payment being processed", f"₹{total:,.0f} for {len(claimed)} job(s) is being sent by {body.method.upper()}. You'll be told when it's done.", "/partner")
    await audit(admin, "partner_payout", "user", pid, {"amount": total, "jobs": len(claimed)})
    return {"ok": True, "amount": total, "jobs": len(claimed), "payout_id": pid_, "status": body.status}


class AdjustIn(BaseModel):
    amount: float = Field(ge=-100000, le=100000)
    reason: str = Field(min_length=3, max_length=200)


@pay_router.post("/admin/partners/{pid}/adjustments")
async def add_adjustment(pid: str, body: AdjustIn, admin: dict = Depends(admin_only)):
    """A bonus (positive) or deduction (negative) added to the next payout."""
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u or not is_human(u) or body.amount == 0:
        raise HTTPException(400, "Choose a partner and a non-zero amount")
    await db.partner_adjustments.insert_one({"id": uid(), "partner_id": pid, "amount": round(body.amount, 2), "reason": body.reason.strip(), "status": "open", "created_at": now_iso(), "created_by": admin["id"]})
    await audit(admin, "partner_adjustment", "user", pid, {"amount": body.amount})
    return {"ok": True}
