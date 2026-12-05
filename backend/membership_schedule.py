"""Repeat schedule for membership visits: "every Saturday at 2:00 PM".

A member picks a weekday and time once per service. We book their covered visits for them, a little ahead of time, and only at
the spacing their plan frequency allows, so a weekly plan can never be used up in one go:
  weekly (4 a month)   -> at least 7 days between visits
  twice a month        -> at least 14 days
  3 a month            -> at least 9 days;  once a month or less -> the monthly cycle already limits it
The same spacing rule applies when a member books by hand (see gap_conflict, used by the quote).
Nothing is ever charged: a scheduled visit is only booked while it is fully covered by the plan.
"""
import logging
import math
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

log = logging.getLogger("schedule")
schedule_router = APIRouter(prefix="/api/membership/schedules")
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def min_gap_days(vpm: float) -> int:
    n = math.ceil(vpm or 0)
    return 0 if n <= 1 else 28 // n


async def gap_conflict(m: dict, service_id: str, vpm: float, on: str, exclude: Optional[str] = None) -> Optional[str]:
    """None when `on` is far enough from the member's other covered visits of this service; else the earliest allowed date."""
    gap = min_gap_days(vpm)
    if not gap:
        return None
    d = date.fromisoformat(on)
    q = {"membership_id": m["id"], "service_id": service_id, "covered": True, **active_booking_filter(),
         "date": {"$gt": (d - timedelta(days=gap)).isoformat(), "$lt": (d + timedelta(days=gap)).isoformat()}}
    if exclude:
        q["id"] = {"$ne": exclude}
    near = [b["date"] async for b in db.bookings.find(q, {"_id": 0, "date": 1})]
    if not near:
        return None
    before = [x for x in near if x <= on]
    return (date.fromisoformat(max(before)) + timedelta(days=gap)).isoformat() if before else (date.fromisoformat(max(near)) + timedelta(days=gap)).isoformat()


def describe(s: dict, vpm: float) -> str:
    return f"Every {DAYS[s['weekday']]} at {s['slot']}" if vpm >= 4 else f"Every {DAYS[s['weekday']]} at {s['slot']}, every {max(min_gap_days(vpm), 7)} days"


class ScheduleIn(BaseModel):
    service_id: str
    weekday: int = Field(ge=0, le=6)
    slot: str = Field(pattern=r"^\d{2}:\d{2}$")


def _server():
    try:
        from backend import server as SV
    except ModuleNotFoundError:
        import server as SV
    return SV


async def fill(s: dict, m: dict, today: Optional[date] = None) -> int:
    """Book the next covered visits of one schedule that fall inside the booking window. Returns how many were booked."""
    SV = _server()
    today = today or today_ist()
    ent = next((e for e in m.get("entitlements") or [] if e["service_id"] == s["service_id"]), None)
    if not ent or m["status"] != "active":
        return 0
    vpm = float(ent.get("visits_per_month") or 0)
    gap = max(min_gap_days(vpm), 7)                       # an occurrence repeats on the same weekday, so never closer than a week
    horizon = today + timedelta(days=int((await get_settings())["booking_days_ahead"]))
    user = await db.users.find_one({"id": s["user_id"]}, {"_id": 0})
    hid = m.get("household_id") or (await db.households.find_one({"user_id": s["user_id"], "archived": {"$ne": True}}, {"_id": 0, "id": 1}) or {}).get("id")
    if not user or not hid:
        return 0
    last = [b["date"] async for b in db.bookings.find({"membership_id": m["id"], "service_id": s["service_id"], "covered": True, **active_booking_filter()}, {"_id": 0, "date": 1}).sort("date", -1).limit(1)]
    earliest = today + timedelta(days=1)
    if last:
        earliest = max(earliest, date.fromisoformat(last[0]) + timedelta(days=gap))
    d = earliest + timedelta(days=(s["weekday"] - earliest.weekday()) % 7)
    made = 0
    while d <= horizon and d <= date.fromisoformat(m["end_date"][:10]):
        if await db.bookings.find_one({"idempotency_key": f"sched:{s['id']}:{d.isoformat()}"}, {"_id": 1}):
            d += timedelta(days=gap)
            continue
        body = SV.BookingIn(service_id=s["service_id"], household_id=hid, units=int(ent.get("units_per_visit") or 1), date=d.isoformat(), slot=s["slot"],
                            idempotency_key=f"sched:{s['id']}:{d.isoformat()}")
        try:
            q = await SV.build_quote(user, body)
            if not q["covered"] or q["total"] > 0:
                log.info(f"schedule {s['id']}: {d} not covered ({q.get('membership_note')})")
                break
            await SV.create_booking(body, user)
            made += 1
        except HTTPException as e:
            if e.status_code == 409:       # that slot is taken: tell the member once and try the next occurrence
                await notify(s["user_id"], "booking_reminder", "Your usual time isn't free",
                             f"{DAYS[s['weekday']]} {d.strftime('%d %b')} at {s['slot']} is full. Pick another time for this visit.", "/membership/included", dedupe=f"sched-full:{s['id']}:{d}")
            else:
                log.info(f"schedule {s['id']} stopped on {d}: {e.detail}")
                break
        d += timedelta(days=gap)
    if made:
        await notify(s["user_id"], "booking_reminder", "Your visits are scheduled", f"{made} visit{'s' if made != 1 else ''} booked: {describe(s, vpm).lower()}.", "/membership/included")
    return made


async def run_schedules() -> int:
    n = 0
    async for s in db.membership_schedules.find({"status": "active"}, {"_id": 0}):
        m = await active_membership(s["user_id"])
        if not m or m["id"] != s["membership_id"] or m["status"] != "active":
            continue
        try:
            n += await fill(s, await membership_view(m))
        except Exception as e:  # noqa: BLE001
            log.error(f"schedule {s.get('id')} failed: {e}")
    return n


@schedule_router.get("")
async def my_schedules(user: dict = Depends(current_user)):
    return await db.membership_schedules.find({"user_id": user["id"], "status": "active"}, {"_id": 0}).to_list(20)


@schedule_router.post("")
async def set_schedule(body: ScheduleIn, user: dict = Depends(current_user)):
    m = await active_membership(user["id"])
    if not m or m["status"] != "active":
        raise HTTPException(400, "Your membership needs to be active to schedule visits")
    mv = await membership_view(m)
    ent = next((e for e in mv.get("entitlements") or [] if e["service_id"] == body.service_id), None)
    if not ent:
        raise HTTPException(404, "That service isn't part of your plan")
    if body.slot not in (await get_settings())["slot_times"]:
        raise HTTPException(400, "Pick one of the available times")
    svc = await db.services.find_one({"id": body.service_id}, {"_id": 0, "available_weekdays": 1})
    if body.weekday not in ((svc or {}).get("available_weekdays") or list(range(7))):
        raise HTTPException(400, f"This service isn't available on {DAYS[body.weekday]}s")
    s = {"id": uid(), "user_id": user["id"], "membership_id": m["id"], "service_id": body.service_id, "weekday": body.weekday, "slot": body.slot,
         "status": "active", "created_at": now_iso()}
    await db.membership_schedules.update_many({"user_id": user["id"], "service_id": body.service_id, "status": "active"}, {"$set": {"status": "replaced"}})
    await db.membership_schedules.insert_one(dict(s))
    booked = await fill(s, mv)
    return {"schedule": s, "booked": booked, "text": describe(s, float(ent.get("visits_per_month") or 0))}


@schedule_router.delete("/{service_id}")
async def stop_schedule(service_id: str, user: dict = Depends(current_user)):
    r = await db.membership_schedules.update_many({"user_id": user["id"], "service_id": service_id, "status": "active"}, {"$set": {"status": "stopped", "stopped_at": now_iso()}})
    if not r.modified_count:
        raise HTTPException(404, "No repeat schedule for this service")
    return {"ok": True}
