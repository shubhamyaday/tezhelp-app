"""Monthly salary for full-time human partners. The admin enters the monthly amount when creating the partner; it is converted to a per-day rate
(26 working days by default, so about 4 days off a month) and recorded as a recurring monthly expense under Salaries, with no GST.
TDS is optional: it is only withheld from what the partner receives, so the cost to TezHelp stays the full monthly salary.
The expense follows the partner: it stops when they are made inactive or banned, and starts again if they come back."""
import calendar
from datetime import date, timedelta
from typing import Optional

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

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
