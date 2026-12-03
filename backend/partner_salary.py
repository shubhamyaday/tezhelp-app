"""Monthly salary for full-time human partners. The admin enters the monthly amount when creating the partner; it is converted to a per-day rate
(26 working days by default, so about 4 days off a month) and recorded as a recurring monthly expense under Salaries, with no GST.
TDS is optional: it is only withheld from what the partner receives, so the cost to TezHelp stays the full monthly salary.
The expense follows the partner: it stops when they are made inactive or banned, and starts again if they come back."""
import calendar
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, DEFAULT_WEEK
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, DEFAULT_WEEK

salary_router = APIRouter(prefix="/api")

DEFAULT_WORKING_DAYS = 26
KIND = "partner_salary"


def clean_salary(monthly: float, working_days: int, tds_pct: float, start: Optional[str]) -> dict:
    monthly, wd, tds = round(float(monthly or 0), 2), int(working_days or DEFAULT_WORKING_DAYS), round(float(tds_pct or 0), 2)
    tds_amt = round(monthly * tds / 100, 2)
    return {"monthly": monthly, "working_days": wd, "off_days": max(30 - wd, 0), "per_day": round(monthly / wd, 2), "tds_pct": tds, "tds_monthly": tds_amt,
            "net_monthly": round(monthly - tds_amt, 2), "start_date": start or today_ist().isoformat()}


def _note(s: dict) -> str:
    n = f"Set from the partner's account. ₹{s['monthly']:,.0f} a month = ₹{s['per_day']:,.2f} a day over {s['working_days']} working days."
    if s["tds_pct"]:
        n += f" TDS {s['tds_pct']:g}% = ₹{s['tds_monthly']:,.2f} withheld; ₹{s['net_monthly']:,.2f} paid to the partner."
    return n


def _doc(u: dict, s: dict, start: str, admin: Optional[dict]) -> dict:
    return {"id": uid(), "date": start, "category": "salaries", "description": f"Salary – {u['name']}"[:120], "amount": s["monthly"], "gst_rate": 0, "itc": False, "payee": u["name"][:80],
            "method": "bank", "repeat": "monthly", "end_date": None, "note": _note(s)[:300], "created_at": now_iso(), "created_by": (admin or {}).get("id", "system"),
            "partner_id": u["id"], "auto": KIND, "tds_pct": s["tds_pct"], "tds_amount": s["tds_monthly"]}


async def sync(pid: str, admin: Optional[dict] = None) -> None:
    """Bring the partner's salary expense in line with their account. Past months are never rewritten: a changed salary applies from next month."""
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u:
        return
    pp = u.get("partner") or {}
    s = pp.get("salary") if pp.get("type", "human") == "human" and pp.get("engagement") == "full_time" else None
    today = today_ist()
    cur = await db.expenses.find_one({"partner_id": pid, "auto": KIND, "deleted": {"$ne": True}, "end_date": None})
    if not s or u.get("status") != "active":                                    # no salary, inactive or banned: stop it
        if cur:
            if cur["date"] > today.isoformat():
                await db.expenses.update_one({"id": cur["id"]}, {"$set": {"deleted": True, "deleted_at": now_iso(), "deleted_by": "system"}})
            else:
                await db.expenses.update_one({"id": cur["id"]}, {"$set": {"end_date": today.isoformat()}})
        return
    if not cur:
        prev = await db.expenses.find({"partner_id": pid, "auto": KIND, "deleted": {"$ne": True}}).sort("end_date", -1).to_list(1)
        if prev and prev[0].get("end_date", "") >= today.replace(day=1).isoformat() and prev[0]["amount"] == s["monthly"]:
            await db.expenses.update_one({"id": prev[0]["id"]}, {"$set": {"end_date": None, "note": _note(s), "tds_pct": s["tds_pct"], "tds_amount": s["tds_monthly"]}})   # back within the same month: no double count
        else:
            await db.expenses.insert_one(_doc(u, s, max(s["start_date"], today.isoformat()) if prev else s["start_date"], admin))
        return
    same = cur["amount"] == s["monthly"]
    if same or cur["date"] > today.isoformat():                                 # name / TDS changes, or a salary that has not started yet: update in place
        await db.expenses.update_one({"id": cur["id"]}, {"$set": {"amount": s["monthly"], "description": f"Salary – {u['name']}"[:120], "payee": u["name"][:80], "note": _note(s)[:300],
                                                                  "tds_pct": s["tds_pct"], "tds_amount": s["tds_monthly"], **({} if same else {"date": s["start_date"]})}})
        return
    last = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
    await db.expenses.update_one({"id": cur["id"]}, {"$set": {"end_date": last.isoformat()}})
    await db.expenses.insert_one(_doc(u, s, (last + timedelta(days=1)).isoformat(), admin))


# ------------------------------------------------------------------ per-day performance
@salary_router.get("/admin/partners/{pid}/performance")
async def performance(pid: str, month: Optional[str] = None, admin: dict = Depends(admin_only)):
    """A human partner's days against what they cost: jobs done and revenue earned each day, set against the per-day salary rate (full-time)
    or the pay on their jobs (part-time). Only days up to today count. Salary cost builds up on each scheduled working day and never goes past the monthly salary."""
    u = await db.users.find_one({"id": pid, "role": "partner"}, {"_id": 0, "pin_hash": 0})
    pp = (u or {}).get("partner") or {}
    if not u or pp.get("type", "human") != "human":
        raise HTTPException(404, "Performance is shown for TezHelp's own partners")
    t = today_ist()
    month = month or t.strftime("%Y-%m")
    try:
        y, m = int(month[:4]), int(month[5:7])
        start, end = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    except (ValueError, IndexError):
        raise HTTPException(400, "Month should look like 2026-12")
    last = min(end, t)
    sal = pp.get("salary") if pp.get("engagement") == "full_time" else None
    wk, leave = pp.get("weekly") or DEFAULT_WEEK, set(pp.get("leave_dates") or [])
    by_day: dict = {}
    if last >= start:
        async for b in db.bookings.find({"assigned_to": pid, "status": "completed", "date": {"$gte": start.isoformat(), "$lte": last.isoformat()}}, {"_id": 0}):
            d = by_day.setdefault(b["date"], {"jobs": 0, "mins": 0, "revenue": 0.0, "job_pay": 0.0})
            d["jobs"] += 1
            d["mins"] += int(b.get("duration_mins") or 0)
            if b.get("payment_status") == "paid":
                d["revenue"] += float(b.get("subtotal") or 0)
            d["job_pay"] += float((b.get("partner_pay") or {}).get("amount") or 0)
    days, acc, d = [], 0.0, start
    while d <= last:
        k = d.isoformat()
        h = wk.get(str(d.weekday())) or {}
        on_leave = k in leave
        working = bool(h.get("on")) and not on_leave
        x = by_day.get(k, {"jobs": 0, "mins": 0, "revenue": 0.0, "job_pay": 0.0})
        if sal:
            cost = min(sal["per_day"], max(sal["monthly"] - acc, 0.0)) if working else 0.0
            acc += cost
        else:
            cost = x["job_pay"]                                                  # part-time: what their jobs paid them
        days.append({"date": k, "weekday": d.strftime("%a"), "working": working, "leave": on_leave, "jobs": x["jobs"], "hours": round(x["mins"] / 60, 1), "revenue": round(x["revenue"], 2),
                     "cost": round(cost, 2), "net": round(x["revenue"] - cost, 2)})
        d += timedelta(days=1)
    worked = [x for x in days if x["working"] or x["jobs"]]
    jobs, revenue, cost = sum(x["jobs"] for x in days), sum(x["revenue"] for x in days), sum(x["cost"] for x in days)
    wd = sum(1 for x in days if x["working"])
    avg_job = revenue / jobs if jobs else 0.0
    tot = {"working_days": wd, "jobs": jobs, "hours": round(sum(x["hours"] for x in days), 1), "revenue": round(revenue, 2), "cost": round(cost, 2), "net": round(revenue - cost, 2),
           "revenue_per_working_day": round(revenue / wd, 2) if wd else 0.0, "cost_per_working_day": round(cost / wd, 2) if wd else 0.0,
           "jobs_per_working_day": round(jobs / wd, 2) if wd else 0.0, "cost_per_job": round(cost / jobs, 2) if jobs else None,
           "revenue_per_job": round(avg_job, 2) if jobs else None, "covers_cost_pct": round(revenue / cost * 100) if cost else None,
           "days_covering_cost": sum(1 for x in worked if x["working"] and x["revenue"] >= x["cost"]), "days_below_cost": sum(1 for x in days if x["working"] and x["revenue"] < x["cost"]),
           "break_even_jobs_per_day": round(sal["per_day"] / avg_job, 2) if sal and avg_job else None}
    return {"partner": {"id": pid, "name": u["name"], "engagement": pp.get("engagement", "full_time")}, "month": month, "salary": sal, "days": days, "totals": tot,
            "note": "Revenue is the visit price excluding GST, counted for completed and paid jobs. Cost is the per-day salary on each scheduled working day (never more than the monthly salary)"
                    if sal else "Part-time: cost is what their completed jobs paid them. Revenue is the visit price excluding GST, for completed and paid jobs."}
