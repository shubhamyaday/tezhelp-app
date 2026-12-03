"""Coordinating TezHelp's own (human) partners on a booking: acceptance, reminders, lateness, no-shows, hand-overs.

Principles (same as vendor jobs)
  * A new assignment has to be accepted. Declining takes the job back to "unassigned" and tells the team; it never silently reassigns.
  * The timers only notify, flag the booking for an admin and tidy up. Choosing a replacement is Tez's job (as a draft an admin approves,
    or automatically if the admin switched that on), and it goes through one guarded function that can't double-assign.
  * Every timer fires at most once per booking (claimed atomically).
  * Nothing here touches money: bookings keep their normal cancel / refund rules.
Bookings assigned before acceptance existed have no `partner_ack` and count as accepted, so nothing changes for them.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only, job_view, my_job
    import backend.vendors as V
    import backend.vendor_ops as VO
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only, job_view, my_job
    import vendors as V
    import vendor_ops as VO

pjobs_router = APIRouter(prefix="/api")
LIVE = ["confirmed", "in_progress"]


def start_of(b: dict) -> Optional[datetime]:
    try:
        return VO.slot_start(b["date"], b["slot"])
    except HTTPException:
        return None


async def flag(b: dict, kind: str, summary: str) -> None:
    await db.bookings.update_one({"id": b["id"]}, {"$set": {"needs_admin": True, "needs_admin_reason": summary},
                                                   "$push": {"history": {"at": now_iso(), "event": f"needs attention: {summary}"}}})
    for a in await V._admins():
        await notify(a, "booking_update", "Booking needs attention", f"{b.get('code', '')}: {summary}"[:140], "/admin")


# ------------------------------------------------------------------ partner replies
@pjobs_router.post("/partner/jobs/{bid}/accept")
async def accept_job(bid: str, user: dict = Depends(partner_only)):
    b = await my_job(bid, user)
    res = await db.bookings.update_one({"id": bid, "assigned_to": user["id"], "status": "confirmed", "partner_ack.status": "pending"},
                                       {"$set": {"partner_ack.status": "accepted", "partner_ack.at": now_iso()},
                                        "$push": {"history": {"at": now_iso(), "event": f"accepted by {user['name']}"}}})
    if res.modified_count:
        await notify(b["user_id"], "booking_update", "Your TezHelp partner is confirmed", f"{user['name'].split(' ')[0]} will do your {b['service_name']}.", f"/bookings/{bid}",
                     dedupe=f"ack:{bid}:{user['id']}")
    elif (b.get("partner_ack") or {}).get("status") not in (None, "accepted"):
        raise HTTPException(409, "This job can't be accepted any more")
    return job_view(await db.bookings.find_one({"id": bid}, {"_id": 0}), user)


class DeclineIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@pjobs_router.post("/partner/jobs/{bid}/decline")
async def decline_job(bid: str, body: DeclineIn, user: dict = Depends(partner_only)):
    """"I can't do this one." The booking goes back to unassigned and the team is told; someone else is found by Tez or the team."""
    b = await my_job(bid, user)
    if b["status"] != "confirmed" or (b.get("progress") or "assigned") != "assigned":
        raise HTTPException(409, "This job has already started, so please call the TezHelp team instead")
    res = await db.bookings.update_one({"id": bid, "assigned_to": user["id"], "status": "confirmed", "progress": "assigned"},
                                       {"$set": {"assigned_to": "", "assigned_name": "", "assigned_photo": "", "progress": "", "partner_ack": None},
                                        "$unset": {"palerts": ""}, "$addToSet": {"declined_by": user["id"]},
                                        "$push": {"history": {"at": now_iso(), "event": f"declined by {user['name']}: {body.reason.strip()[:100]}"}}})
    if not res.modified_count:
        raise HTTPException(409, "This job is no longer assigned to you")
    st = start_of(b)
    hrs = f"{max((st - V._now()).total_seconds() / 3600, 0):.0f}" if st else "?"
    await flag({**b, "id": bid}, "declined", f"{user['name']} can't do it ({body.reason.strip()[:60]}). Starts in about {hrs}h and needs another partner")
    return {"ok": True}


# ------------------------------------------------------------------ timers
async def _claim(bid: str, key: str) -> bool:
    res = await db.bookings.update_one({"id": bid, f"palerts.{key}": {"$exists": False}}, {"$set": {f"palerts.{key}": now_iso()}})
    return bool(res.modified_count)


async def partner_tick(now: Optional[datetime] = None) -> dict:
    """Watches upcoming and current bookings. Safe to run as often as you like."""
    now = now or V._now()
    pol = await VO.policy()
    done: dict = {}

    def hit(k):
        done[k] = done.get(k, 0) + 1
    lo = (today_ist() - timedelta(days=1)).isoformat()
    hi = (today_ist() + timedelta(days=4)).isoformat()
    async for b in db.bookings.find({"status": {"$in": LIVE}, "date": {"$gte": lo, "$lte": hi}}, {"_id": 0}):
        bid = b["id"]
        st = start_of(b)
        if not st:
            continue
        until_h = (st - now).total_seconds() / 3600
        late_m = (now - st).total_seconds() / 60
        pid = b.get("assigned_to")
        if not pid:
            if b["status"] == "confirmed" and -1 <= until_h <= pol["unassigned_window_hours"] and await _claim(bid, "unassigned"):
                await flag(b, "unassigned", f"No partner on this booking and it starts in about {max(until_h, 0):.0f}h"); hit("unassigned")
            continue
        ack = b.get("partner_ack") or {}
        if ack.get("status") == "pending":
            age = (now - (V._parse(ack.get("asked_at")) or now)).total_seconds() / 60
            if (age >= pol["ack_escalate_mins"] or 0 < until_h <= 2) and await _claim(bid, "ack_escalate"):
                await flag(b, "ack", f"{b.get('assigned_name') or 'The partner'} hasn't accepted this job"); hit("ack_escalate")
            elif age >= pol["ack_remind_mins"] and await _claim(bid, "ack_remind"):
                await notify(pid, "booking_update", "Please accept your job", f"{b['service_name']} on {b['date']} at {b['slot']}", "/partner"); hit("ack_remind")
        if b["status"] == "confirmed" and (b.get("progress") or "assigned") == "assigned":
            if 0 < until_h <= 24 and await _claim(bid, "remind_24h"):
                await notify(pid, "booking_update", "Job tomorrow", f"{b['service_name']} at {b['slot']}", "/partner"); hit("remind_24h")
            if 0 < until_h <= 1 and await _claim(bid, "remind_1h"):
                await notify(pid, "booking_update", "Job in an hour", f"{b['service_name']} at {b['slot']}. Mark yourself on the way when you leave.", "/partner"); hit("remind_1h")
            if late_m >= pol["partner_no_show_mins"] and await _claim(bid, "no_show_flag"):
                await flag(b, "no_show", f"{b.get('assigned_name') or 'The partner'} hasn't started {pol['partner_no_show_mins']} minutes after the slot")
                await notify(b["user_id"], "booking_update", "We're sorry you're waiting", "We're looking into this now and will contact you shortly.", f"/bookings/{bid}"); hit("no_show_flag")
            elif late_m >= pol["partner_late_escalate_mins"] and await _claim(bid, "late_escalate"):
                await flag(b, "late", f"Partner is {pol['partner_late_escalate_mins']}+ minutes late and hasn't set off")
                await notify(b["user_id"], "booking_update", "Your partner is running late", "We've asked them for an update.", f"/bookings/{bid}"); hit("late_escalate")
            elif late_m >= pol["partner_late_ping_mins"] and await _claim(bid, "late_ping"):
                await notify(pid, "booking_update", "Are you on the way?", "Your slot has started. Please update the customer.", "/partner"); hit("late_ping")
        if b["status"] == "in_progress" and b.get("started_at"):
            s0 = V._parse(b["started_at"])
            if s0 and (now - s0).total_seconds() / 60 >= int(b.get("duration_mins") or 60) + pol["stall_extra_mins"] and await _claim(bid, "stalled"):
                await flag(b, "stalled", "The visit has been in progress much longer than planned"); hit("stalled")
    return done


async def partner_job_loop():
    import asyncio
    import logging
    while True:
        try:
            await partner_tick()
        except Exception as e:  # noqa: BLE001
            logging.getLogger("partner_ops").error(f"partner tick failed: {e}")
        try:
            try:
                from backend.capacity_watch import risk_scan
            except ModuleNotFoundError:
                from capacity_watch import risk_scan
            await risk_scan()
        except Exception as e:  # noqa: BLE001
            logging.getLogger("partner_ops").error(f"risk scan failed: {e}")
        try:
            try:
                from backend.partners import ack_scan
            except ModuleNotFoundError:
                from partners import ack_scan
            await ack_scan()
        except Exception as e:  # noqa: BLE001
            logging.getLogger("partner_ops").error(f"acceptance scan failed: {e}")
        await asyncio.sleep(300)


# ------------------------------------------------------------------ admin
@pjobs_router.post("/admin/bookings/{bid}/clear-flag")
async def clear_flag(bid: str, admin: dict = Depends(admin_only)):
    res = await db.bookings.update_one({"id": bid}, {"$set": {"needs_admin": False}, "$push": {"history": {"at": now_iso(), "event": f"attention flag cleared by {admin.get('name') or 'admin'}"}}})
    if not res.matched_count:
        raise HTTPException(404, "Booking not found")
    await audit(admin, "booking_flag_cleared", "booking", bid, {})
    return {"ok": True}
