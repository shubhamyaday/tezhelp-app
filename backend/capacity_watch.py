"""Watches upcoming jobs that already have a partner and notices when that partner can no longer do them: they went on leave, were made
inactive or removed, changed their hours, went offline just before the visit, or were double-booked.

It never swaps anyone itself. A job at risk is marked (`at_risk`), the team is told, and Tez's planner (vendor_agent.plan_booking) proposes a
replacement straight away, without waiting for the usual 72-hour window. It goes through the same guarded assignment as every other change.
Safe to run as often as you like: each reason is raised once per booking."""
from datetime import datetime, timedelta
from typing import Optional

try:
    from backend.core import *  # noqa
    from backend.core import _overlaps
    import backend.partner_ops as PO
    import backend.vendor_ops as VO
    import backend.vendors as V
except ModuleNotFoundError:
    from core import *  # noqa
    from core import _overlaps
    import partner_ops as PO
    import vendor_ops as VO
    import vendors as V

HORIZON_DAYS = 16
OFFLINE_WINDOW_HOURS = 2


def risk_of(b: dict, u: Optional[dict], now: datetime) -> Optional[str]:
    """Why this partner can't do this job, or None when they can."""
    if not u:
        return "the partner's account was removed"
    if u.get("status") != "active":
        return f"the partner is {u.get('status') or 'unavailable'}"
    pp = u.get("partner") or {}
    if b["date"] in (pp.get("leave_dates") or []):
        return "the partner is on leave that day"
    dur = int(b.get("duration_mins") or 60)
    if not partner_works({**u, "partner": {**pp, "online": True}}, b["date"], b["slot"], dur):
        return "the visit is outside the partner's working hours"
    try:
        st = VO.slot_start(b["date"], b["slot"])
    except HTTPException:
        return None
    if not pp.get("online", True) and 0 < (st - now).total_seconds() / 3600 <= OFFLINE_WINDOW_HOURS:
        return "the partner is offline shortly before the visit"
    return None


async def risk_scan(now: Optional[datetime] = None, partner_id: str = "") -> dict:
    now = now or V._now()
    lo, hi = today_ist().isoformat(), (today_ist() + timedelta(days=HORIZON_DAYS)).isoformat()
    q: dict = {"status": "confirmed", "date": {"$gte": lo, "$lte": hi}, "assigned_to": {"$nin": ["", None]}}
    if partner_id:
        q["assigned_to"] = partner_id
    jobs = [b async for b in db.bookings.find(q, {"_id": 0})]
    users = {u["id"]: u async for u in db.users.find({"id": {"$in": list({b["assigned_to"] for b in jobs})}}, {"_id": 0, "pin_hash": 0})}
    out = {"checked": 0, "at_risk": 0, "new": 0, "cleared": 0}
    by_partner: dict = {}
    for b in jobs:
        if (b.get("progress") or "assigned") != "assigned":                  # already under way: not ours to re-plan
            continue
        out["checked"] += 1
        by_partner.setdefault((b["assigned_to"], b["date"]), []).append(b)
        why = risk_of(b, users.get(b["assigned_to"]), now)
        if why:
            await _mark(b, why, out)
        elif (b.get("at_risk") or {}).get("reason", "").startswith("double-booked"):
            pass                                                                # handled below
        elif b.get("at_risk"):
            await db.bookings.update_one({"id": b["id"]}, {"$unset": {"at_risk": ""}, "$push": {"history": {"at": now_iso(), "event": "no longer at risk"}}})
            out["cleared"] += 1
    for (pid, ds), items in by_partner.items():                                   # two visits that really overlap: the later booking is the one at risk
        items.sort(key=lambda x: (x.get("created_at") or "", x["id"]))
        for i, b in enumerate(items):
            if b.get("at_risk") and not b["at_risk"]["reason"].startswith("double-booked"):
                continue
            clash = next((a for a in items[:i] if _overlaps(a, b["slot"], int(b.get("duration_mins") or 60))), None)
            if clash:
                await _mark(b, f"double-booked with {clash.get('code') or clash['id']}", out)
            elif b.get("at_risk"):
                await db.bookings.update_one({"id": b["id"]}, {"$unset": {"at_risk": ""}})
                out["cleared"] += 1
    return out


async def _mark(b: dict, why: str, out: dict) -> None:
    out["at_risk"] += 1
    res = await db.bookings.update_one({"id": b["id"], "at_risk.reason": {"$ne": why}},
                                       {"$set": {"at_risk": {"reason": why, "at": now_iso()}}, "$push": {"history": {"at": now_iso(), "event": f"at risk: {why}"}}})
    if res.modified_count:
        out["new"] += 1
        await PO.flag(b, "at_risk", f"{b.get('assigned_name') or 'The partner'} may not make it: {why}. Tez will suggest a replacement")
