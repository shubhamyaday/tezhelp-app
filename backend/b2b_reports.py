"""The admin home screen ("Today") and the monthly report per client."""
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    from backend.b2b_attendance import ensure_day, ist_now, state_of, _view
    from backend.b2b_checklist import ensure_run
    from backend.b2b_billing import month_range, service_days
    from backend.b2b_tickets import ACTIVE, SLA_HOURS
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    from b2b_attendance import ensure_day, ist_now, state_of, _view
    from b2b_checklist import ensure_run
    from b2b_billing import month_range, service_days
    from b2b_tickets import ACTIVE, SLA_HOURS

reports_router = APIRouter(prefix="/api")


@reports_router.get("/admin/b2b/today")
async def today(admin: dict = Depends(admin_only)):
    d = today_ist().isoformat()
    now = ist_now()
    await ensure_day(d)
    rows = await db.b2b_attendance.find({"date": d, "status": {"$ne": "leave"}}, {"_id": 0}).to_list(2000)
    views = await _view(rows, now)
    c = {"expected": len(views), "in": 0, "done": 0, "late": 0, "missing": 0, "upcoming": 0}
    attention = []
    for v in views:
        s = v["state"]
        if s in ("in", "no_checkout"):
            c["in"] += 1
        elif s == "done":
            c["done"] += 1
        elif s in ("late_not_in", "no_show", "absent"):
            c["missing"] += 1
            attention.append({"id": v["id"], "partner_name": v["partner_name"], "partner_mobile": v["partner_mobile"], "client_name": v["client_name"], "site_name": v["site_name"], "start": v["start"], "state": s})
        else:
            c["upcoming"] += 1
        if v.get("late_minutes"):
            c["late"] += 1
    attention.sort(key=lambda x: x["start"])

    tk = {"active": 0, "unassigned": 0, "overdue": 0, "to_review": await db.b2b_tickets.count_documents({"status": "resolved", "handler": {"$ne": "office"}})}
    urgent = []
    async for t in db.b2b_tickets.find({"status": {"$in": list(ACTIVE)}, "handler": {"$ne": "office"}}, {"_id": 0}).sort("created_at", 1):
        tk["active"] += 1
        old = (now - datetime.fromisoformat(t["created_at"])).total_seconds() > SLA_HOURS * 3600
        if t["status"] == "open":
            tk["unassigned"] += 1
            if old:
                tk["overdue"] += 1
        if t["priority"] == "urgent" or (t["status"] == "open" and old):
            urgent.append({"id": t["id"], "ticket_no": t["ticket_no"], "title": t["title"], "status": t["status"], "priority": t["priority"], "overdue": t["status"] == "open" and old})

    done = total = 0
    for site_id in {r["site_id"] for r in rows}:
        run = await ensure_run(site_id, d)
        if run:
            total += len(run["items"])
            done += sum(1 for i in run["items"] if i["done"])

    inv = {"outstanding": 0.0, "overdue": 0.0, "overdue_count": 0, "drafts": await db.b2b_invoices.count_documents({"status": "draft"})}
    async for i in db.b2b_invoices.find({"status": "issued"}, {"_id": 0}):
        bal = r2(i["total"] - (i.get("paid_amount") or 0) - (i.get("tds_amount") or 0))
        inv["outstanding"] = r2(inv["outstanding"] + bal)
        if (i.get("due_date") or "9999") < d:
            inv["overdue"] = r2(inv["overdue"] + bal)
            inv["overdue_count"] += 1
    last_month = (today_ist().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    to_bill = [c_id async for c_id in _unbilled(last_month)]
    return {"date": d, "attendance": c, "attention": attention[:12], "tickets": tk, "urgent_tickets": urgent[:6],
            "checklists": {"done": done, "total": total, "pct": round(100 * done / total) if total else None},
            "invoices": inv, "to_bill": {"month": last_month, "count": len(to_bill)},
            "enquiries": await db.office_leads.count_documents({"status": "new"}),
            "clients": {"live": await db.b2b_clients.count_documents({"status": {"$in": ["trial", "active"]}})}}


async def _unbilled(month: str):
    """Live clients with a fee who have no invoice yet for the month."""
    billed = {i["client_id"] async for i in db.b2b_invoices.find({"month": month, "status": {"$ne": "void"}}, {"client_id": 1})}
    async for c in db.b2b_clients.find({"status": {"$in": ["trial", "active"]}, "monthly_fee": {"$gt": 0}}, {"_id": 0, "id": 1}):
        if c["id"] not in billed:
            yield c["id"]


@reports_router.get("/admin/b2b/reports/monthly")
async def monthly(month: Optional[str] = None, admin: dict = Depends(admin_only)):
    m = month or today_ist().strftime("%Y-%m")
    first, last = month_range(m)
    if first > today_ist():
        raise HTTPException(400, "That month hasn't started")
    if first < today_ist() - timedelta(days=62 + 31):
        raise HTTPException(400, "That month is too far back")
    top = min(last, today_ist())
    sd = await service_days(m)
    now = ist_now()
    clients = [c async for c in db.b2b_clients.find({"status": {"$in": ["trial", "active", "paused"]}}, {"_id": 0}).sort("name", 1)]
    rows = await db.b2b_attendance.find({"date": {"$gte": first.isoformat(), "$lte": top.isoformat()}}, {"_id": 0}).to_list(50000)
    att: dict = {}
    for r in rows:
        if state_of(r, now) in ("upcoming", "open", "leave"):
            continue
        a = att.setdefault(r["client_id"], {"shifts": 0, "verified": 0, "late": 0})
        a["shifts"] += 1
        if r["status"] in ("checked_in", "checked_out", "present"):
            a["verified"] += 1
        if r.get("late_minutes"):
            a["late"] += 1
    sites = [s async for s in db.b2b_sites.find({"checklist.0": {"$exists": True}}, {"_id": 0, "id": 1, "client_id": 1, "shift": 1})]
    cl: dict = {}
    d = first
    while d <= top:
        for s in sites:
            if d.weekday() in (s.get("shift") or {}).get("days", []):
                await ensure_run(s["id"], d.isoformat())
        d += timedelta(days=1)
    async for run in db.b2b_checklist_runs.find({"date": {"$gte": first.isoformat(), "$lte": top.isoformat()}}, {"_id": 0}):
        o = cl.setdefault(run["client_id"], {"done": 0, "total": 0})
        o["total"] += len(run["items"])
        o["done"] += sum(1 for i in run["items"] if i["done"])
    tix: dict = {}
    async for t in db.b2b_tickets.find({"created_at": {"$regex": f"^{m}"}}, {"_id": 0}):
        o = tix.setdefault(t["client_id"], {"raised": 0, "fixed": 0, "open": 0, "hours": []})
        o["raised"] += 1
        if t["status"] in ("resolved", "closed") and t.get("resolved_at"):
            o["fixed"] += 1
            o["hours"].append((datetime.fromisoformat(t["resolved_at"]) - datetime.fromisoformat(t["created_at"])).total_seconds() / 3600)
        elif t["status"] in ACTIVE:
            o["open"] += 1
    invs = {i["client_id"]: i async for i in db.b2b_invoices.find({"month": m, "status": {"$ne": "void"}}, {"_id": 0})}
    out = []
    for c in clients:
        cid = c["id"]
        a = att.get(cid, {"shifts": 0, "verified": 0, "late": 0})
        s = sd.get(cid, {"days": 0, "missed": 0, "missed_dates": []})
        k = cl.get(cid, {"done": 0, "total": 0})
        t = tix.get(cid, {"raised": 0, "fixed": 0, "open": 0, "hours": []})
        inv = invs.get(cid)
        out.append({"client_id": cid, "client_name": c["name"], "status": c["status"], "monthly_fee": c.get("monthly_fee", 0),
                    "service_days": s["days"], "missed_days": s["missed"], "missed_dates": s["missed_dates"],
                    "service_pct": round(100 * (s["days"] - s["missed"]) / s["days"]) if s["days"] else None,
                    "shifts": a["shifts"], "verified_shifts": a["verified"], "late_shifts": a["late"],
                    "checklist_done": k["done"], "checklist_total": k["total"], "checklist_pct": round(100 * k["done"] / k["total"]) if k["total"] else None,
                    "tickets_raised": t["raised"], "tickets_fixed": t["fixed"], "tickets_open": t["open"], "avg_fix_hours": round(sum(t["hours"]) / len(t["hours"]), 1) if t["hours"] else None,
                    "invoice": {"id": inv["id"], "number": inv.get("number"), "status": inv["status"], "total": inv["total"]} if inv else None})
    sums = {"service_days": sum(r["service_days"] for r in out), "missed_days": sum(r["missed_days"] for r in out), "tickets_raised": sum(r["tickets_raised"] for r in out),
            "tickets_fixed": sum(r["tickets_fixed"] for r in out), "checklist_done": sum(r["checklist_done"] for r in out), "checklist_total": sum(r["checklist_total"] for r in out),
            "billed": r2(sum(r["invoice"]["total"] for r in out if r["invoice"] and r["invoice"]["status"] in ("issued", "paid")))}
    sums["service_pct"] = round(100 * (sums["service_days"] - sums["missed_days"]) / sums["service_days"]) if sums["service_days"] else None
    sums["checklist_pct"] = round(100 * sums["checklist_done"] / sums["checklist_total"]) if sums["checklist_total"] else None
    return {"month": m, "clients": out, "totals": sums}
