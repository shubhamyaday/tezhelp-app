"""Background alerts for the office team. Runs every few minutes inside the app (same switch as the other background jobs).

1. A shift started and nobody checked in: staff get a nudge 10 minutes after the start, the admins get an alert at 15 minutes.
   Each shift is claimed once, so a restart or a second pass never sends the same alert twice.
2. On the 1st of the month, from 9 AM IST: a reminder to invoice last month (and any money already overdue).
Alerts are in-app notifications plus a phone push where the app is installed. They also show on the Today screen.
"""
import asyncio
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    from backend.b2b_attendance import ensure_day, ist_now, LATE_MIN
    from backend.b2b_reports import _unbilled
    from backend.b2b_replace import alert_office_late
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    from b2b_attendance import ensure_day, ist_now, LATE_MIN
    from b2b_reports import _unbilled
    from b2b_replace import alert_office_late

alerts_router = APIRouter(prefix="/api")

NUDGE_MIN = 10            # staff reminder, minutes after the shift starts
GIVE_UP_HOURS = 2         # don't raise a late alert for a shift that ended more than this long ago (e.g. after downtime)
LOOP_SECONDS = 300
BILL_HOUR = 9
TYPE = "b2b_alert"


def _at(d: str, hhmm: str) -> datetime:
    y, m, dd = (int(x) for x in d.split("-"))
    h, mi = (int(x) for x in hhmm.split(":"))
    return datetime(y, m, dd, h, mi, tzinfo=IST)


async def _admins() -> list:
    return [u["id"] async for u in db.users.find({"role": "admin", "status": "active"}, {"id": 1})]


async def _tell_admins(title: str, body: str, dedupe: str) -> None:
    for aid in await _admins():
        await notify(aid, TYPE, title, body, "/admin", dedupe=f"{dedupe}:{aid}", must_see=True)


async def check_shifts(now: datetime) -> dict:
    d = now.date().isoformat()
    await ensure_day(d)
    out = {"nudged": 0, "alerted": 0}
    names: dict = {}
    sites: dict = {}
    fresh = []
    async for r in db.b2b_attendance.find({"date": d, "status": "scheduled"}, {"_id": 0}):
        start, end = _at(d, r["start"]), _at(d, r["end"])
        if now > end + timedelta(hours=GIVE_UP_HOURS):
            continue
        if now >= start + timedelta(minutes=NUDGE_MIN) and now <= end and not r.get("nudged_at"):
            claim = await db.b2b_attendance.update_one({"id": r["id"], "nudged_at": {"$exists": False}}, {"$set": {"nudged_at": now.isoformat()}})
            if claim.modified_count:
                await notify(r["partner_id"], "account", "Please check in", f"Your shift at your site started at {r['start']}. Open the TezHelp app and check in with a selfie.", "/partner", dedupe=f"b2b_nudge:{r['id']}", must_see=True)
                out["nudged"] += 1
        if now >= start + timedelta(minutes=LATE_MIN) and not r.get("alerted_at"):
            claim = await db.b2b_attendance.update_one({"id": r["id"], "alerted_at": {"$exists": False}}, {"$set": {"alerted_at": now.isoformat()}})
            if claim.modified_count:
                fresh.append(r)
    for r in fresh:
        if r["partner_id"] not in names:
            u = await db.users.find_one({"id": r["partner_id"]}, {"name": 1}) or {}
            names[r["partner_id"]] = u.get("name", "Staff")
        if r["site_id"] not in sites:
            s = await db.b2b_sites.find_one({"id": r["site_id"]}, {"name": 1}) or {}
            c = await db.b2b_clients.find_one({"id": r["client_id"]}, {"name": 1}) or {}
            sites[r["site_id"]] = f"{c.get('name', '')} · {s.get('name', '')}"
    for r in fresh:                                    # the office hears too, with a replacement offer
        try:
            await alert_office_late(r, names[r["partner_id"]], sites[r["site_id"]].split(" · ", 1)[-1])
        except Exception as e:
            logger.error(f"office late alert failed: {e}")
    if len(fresh) > 3:
        lines = "; ".join(f"{names[r['partner_id']]} ({sites[r['site_id']]}, {r['start']})" for r in fresh[:6]) + ("…" if len(fresh) > 6 else "")
        await _tell_admins(f"{len(fresh)} staff have not checked in", lines, f"b2b_late_batch:{d}:{now.strftime('%H%M')}")
        out["alerted"] = len(fresh)
    else:
        for r in fresh:
            await _tell_admins(f"{names[r['partner_id']]} has not checked in", f"{sites[r['site_id']]}. The shift started at {r['start']}. Call them or arrange cover.", f"b2b_late:{r['id']}")
            out["alerted"] += 1
    return out


async def invoice_reminder(now: datetime) -> bool:
    if now.day != 1 or now.hour < BILL_HOUR:
        return False
    prev = (now.date().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    ids = [c async for c in _unbilled(prev)]
    drafts = await db.b2b_invoices.count_documents({"status": "draft"})
    overdue, overdue_n = 0.0, 0
    async for i in db.b2b_invoices.find({"status": "issued"}, {"_id": 0}):
        bal = r2(i["total"] - (i.get("paid_amount") or 0) - (i.get("tds_amount") or 0))
        if bal > 0 and (i.get("due_date") or "9999") < now.date().isoformat():
            overdue, overdue_n = r2(overdue + bal), overdue_n + 1
    if not ids and not drafts and not overdue_n:
        return False
    label = datetime.strptime(prev + "-01", "%Y-%m-%d").strftime("%B %Y")
    parts = []
    if ids:
        parts.append(f"{len(ids)} client{'s' if len(ids) > 1 else ''} not yet invoiced for {label}")
    if drafts:
        parts.append(f"{drafts} draft{'s' if drafts > 1 else ''} to issue")
    if overdue_n:
        parts.append(f"Rs {overdue:,.0f} overdue on {overdue_n} invoice{'s' if overdue_n > 1 else ''}")
    await _tell_admins(f"Time to invoice for {label}", ". ".join(parts) + ". Open Billing to create and send them.", f"b2b_bill:{prev}")
    return True


async def run_alerts(now: Optional[datetime] = None) -> dict:
    now = now or ist_now()
    out = await check_shifts(now)
    out["invoice_reminder"] = await invoice_reminder(now)
    return out


async def alert_loop():
    while True:
        try:
            await run_alerts()
        except Exception as e:
            logger.error(f"office alerts failed: {e}")
        await asyncio.sleep(LOOP_SECONDS)


# ---------------------------------------------------------------- the Today screen shows these
@alerts_router.get("/admin/b2b/alerts")
async def my_alerts(admin: dict = Depends(admin_only)):
    rows = await db.notifications.find({"user_id": admin["id"], "type": TYPE}, {"_id": 0, "id": 1, "title": 1, "body": 1, "read": 1, "created_at": 1}).sort("created_at", -1).to_list(15)
    return {"alerts": rows, "unread": sum(1 for r in rows if not r["read"])}


@alerts_router.post("/admin/b2b/alerts/read")
async def read_alerts(admin: dict = Depends(admin_only)):
    await db.notifications.update_many({"user_id": admin["id"], "type": TYPE, "read": False}, {"$set": {"read": True}})
    return {"ok": True}
