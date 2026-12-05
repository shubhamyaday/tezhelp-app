"""Pause a membership for up to 30 days. The days paused are added to the end date, so the member loses nothing.

Rules (change the constants to change the policy):
 - one pause is 1 to MAX_PAUSE_DAYS days
 - at most MAX_PAUSE_DAYS paused days in any rolling 12 months, so a pause can't be used to skip paying all year
 - no covered visit may be booked inside the pause window (move or cancel it first)
 - autopay is paused with it and resumed afterwards, so the member is not charged while paused
 - it ends on its own on the last day, or earlier when the member resumes; only the days actually paused are added
"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.membership_engine import _thread, pretty_date, razorpay_client
except ModuleNotFoundError:
    from core import *  # noqa
    from membership_engine import _thread, pretty_date, razorpay_client

pause_router = APIRouter(prefix="/api")
MAX_PAUSE_DAYS = 30
WINDOW_DAYS = 365


class PauseIn(BaseModel):
    days: int = Field(ge=1, le=MAX_PAUSE_DAYS)


def _used_in_window(m: dict, today: date) -> int:
    """Paused days (finished or planned) in the last 12 months."""
    cut = today - timedelta(days=WINDOW_DAYS)
    return sum(int(p.get("days", 0)) for p in (m.get("pauses") or []) if date.fromisoformat(p["from"]) >= cut)


def allowance(m: dict, today: date | None = None) -> dict:
    today = today or today_ist()
    left = max(0, MAX_PAUSE_DAYS - _used_in_window(m, today))
    return {"max_days": MAX_PAUSE_DAYS, "days_left": left, "can_pause": m.get("status") == "active" and left > 0}


async def _autopay(m: dict, pause: bool) -> None:
    ap = m.get("autopay") or {}
    sid = ap.get("subscription_id")
    if not sid or ap.get("status") not in ("active", "halted"):
        return
    rz = razorpay_client()
    if pause:
        await _thread(rz.subscription.pause, sid, {"pause_at": "now"})
    else:
        await _thread(rz.subscription.resume, sid, {"resume_at": "now"})


async def start_pause(m: dict, days: int, who: str, admin: bool = False) -> dict:
    today = today_ist()
    if m["status"] != "active":
        raise HTTPException(400, "Only an active membership can be paused")
    if not admin:
        left = MAX_PAUSE_DAYS - _used_in_window(m, today)
        if days > left:
            raise HTTPException(400, f"You can pause for {MAX_PAUSE_DAYS} days in a year. {max(0, left)} day{'s' if left != 1 else ''} left." if left > 0
                                else f"You have used the {MAX_PAUSE_DAYS} pause days for this year.")
    until = today + timedelta(days=days)
    clash = await db.bookings.count_documents({"membership_id": m["id"], "covered": True, **active_booking_filter(),
                                               "date": {"$gte": today.isoformat(), "$lt": until.isoformat()}})
    if clash:
        raise HTTPException(409, f"You have {clash} covered visit{'s' if clash != 1 else ''} booked in this period. Reschedule or cancel {'them' if clash != 1 else 'it'} first.")
    try:
        await _autopay(m, True)
    except Exception as e:  # noqa: BLE001
        logger.error(f"autopay pause failed: {e}")
        raise HTTPException(502, "Could not pause autopay right now, so the membership was not paused. Please try again.")
    rec = {"from": today.isoformat(), "until": until.isoformat(), "days": days, "by": who}
    await db.memberships.update_one({"id": m["id"]}, {"$set": {"status": "paused", "pause": rec}, "$push": {"pauses": rec, "history": {"at": now_iso(), "event": f"paused {days} days by {who}"}}})
    await notify(m["user_id"], "membership", "Membership paused", f"Paused until {pretty_date(until.isoformat())}. Your validity is extended by the days you pause.", "/(tabs)/membership")
    return await db.memberships.find_one({"id": m["id"]}, {"_id": 0})


async def end_pause(m: dict, who: str) -> dict:
    """Resume, and add the days actually paused to the end date (and shift the visit cycles by the same days)."""
    if m["status"] != "paused":
        raise HTTPException(400, "This membership is not paused")
    today = today_ist()
    p = m.get("pause") or {"from": today.isoformat(), "days": 0, "until": today.isoformat()}
    frm, planned = date.fromisoformat(p["from"]), int(p.get("days", 0))
    actual = max(0, min((today - frm).days, planned if planned else 10**6))
    new_end = (date.fromisoformat(m["end_date"][:10]) + timedelta(days=actual)).isoformat()
    try:
        await _autopay(m, False)
    except Exception as e:  # noqa: BLE001
        logger.error(f"autopay resume failed: {e}")
    sets = {"status": "active", "end_date": new_end}
    await db.memberships.update_one({"id": m["id"]}, {"$set": sets, "$unset": {"pause": ""}, "$inc": {"pause_shift_days": actual},
                                                      "$push": {"history": {"at": now_iso(), "event": f"resumed by {who}; +{actual} days"}}})
    if actual != planned:   # keep the ledger honest when resumed early
        await db.memberships.update_one({"id": m["id"], "pauses.from": p["from"]}, {"$set": {"pauses.$.days": actual}})
    await notify(m["user_id"], "membership", "Membership active again", f"Your membership is valid until {pretty_date(new_end)}.", "/(tabs)/membership")
    return await db.memberships.find_one({"id": m["id"]}, {"_id": 0})


async def auto_resume_due() -> int:
    n = 0
    async for m in db.memberships.find({"status": "paused", "pause.until": {"$lte": today_ist().isoformat()}}, {"_id": 0}):
        try:
            await end_pause(m, "system")
            n += 1
        except Exception as e:  # noqa: BLE001
            logger.error(f"auto resume failed for {m.get('id')}: {e}")
    return n


@pause_router.post("/memberships/pause")
async def pause(body: PauseIn, user: dict = Depends(current_user)):
    m = await active_membership(user["id"])
    if not m:
        raise HTTPException(404, "No membership to pause")
    m2 = await start_pause(m, body.days, "customer")
    return {"membership": await membership_view(m2), "allowance": allowance(m2)}


@pause_router.post("/memberships/resume")
async def resume(user: dict = Depends(current_user)):
    m = await active_membership(user["id"])
    if not m or m["status"] != "paused":
        raise HTTPException(404, "Your membership is not paused")
    m2 = await end_pause(m, "customer")
    return {"membership": await membership_view(m2), "allowance": allowance(m2)}


@pause_router.get("/memberships/pause")
async def pause_info(user: dict = Depends(current_user)):
    m = await active_membership(user["id"])
    if not m:
        return {"allowance": None}
    return {"allowance": allowance(m), "pause": m.get("pause")}
