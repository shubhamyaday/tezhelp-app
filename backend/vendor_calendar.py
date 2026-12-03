"""Vendor job calendar and availability.

The vendor sets weekly working hours and can block any time (a job taken outside TezHelp, personal time). Every TezHelp job the vendor has
(booked or being proposed) is on the calendar automatically; it is derived from the job itself, so it can never drift out of date.
Customers and Tez pick from the slots that are left. A vendor who has not set working hours yet is not restricted (the old behaviour).
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    import backend.vendors as V
except ModuleNotFoundError:
    from core import *  # noqa
    import vendors as V

cal_router = APIRouter(prefix="/api")

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
IST_TZ = timezone(timedelta(hours=5, minutes=30))
HORIZON_DAYS = 30
LIVE_JOB = ("won", "started", "redo_requested")


class HoursIn(BaseModel):
    working_hours: dict = Field(description="{'mon': ['09:00','18:00'], 'sun': null, ...}")
    slot_mins: int = Field(120, ge=30, le=480)


class BlockIn(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    start: str = Field("00:00", pattern=r"^\d{2}:\d{2}$")
    end: str = Field("23:59", pattern=r"^\d{2}:\d{2}$")
    note: str = Field("", max_length=120)


def _at(date_s: str, hhmm: str) -> datetime:
    try:
        return datetime.fromisoformat(f"{date_s}T{hhmm}:00").replace(tzinfo=IST_TZ)
    except ValueError:
        raise HTTPException(400, "Invalid date or time")


def _clean_hours(wh: dict) -> dict:
    out = {}
    for d in DAYS:
        v = wh.get(d)
        if not v:
            out[d] = None
            continue
        if not (isinstance(v, (list, tuple)) and len(v) == 2):
            raise HTTPException(400, f"Hours for {d} must be a start and an end time")
        a, b = str(v[0]), str(v[1])
        try:
            ta, tb = datetime.strptime(a, "%H:%M"), datetime.strptime(b, "%H:%M")
        except ValueError:
            raise HTTPException(400, f"Hours for {d} must look like 09:00")
        if tb <= ta:
            raise HTTPException(400, f"{d.upper()}: the end must be after the start")
        out[d] = [a, b]
    return out


async def _vendor(vid: str) -> dict:
    u = await db.users.find_one({"id": vid}, {"partner": 1}) or {}
    return (u.get("partner") or {}).get("vendor") or {}


async def job_windows(vendor_id: str, exclude_lead: str = "") -> list[dict]:
    """TezHelp jobs on this vendor's calendar: booked visits and visit times still being proposed."""
    out = []
    async for l in db.vendor_leads.find({"vendor_id": vendor_id, "status": {"$in": list(LIVE_JOB)}}, {"_id": 0}):
        if l["id"] == exclude_lead:
            continue
        r = await db.te_requests.find_one({"_id": l["request_id"]}, {"category": 1}) or {}
        title = (r.get("category") or "TezHelp job").replace("_", " ").title()
        for key, tentative in (("schedule", False), ("schedule_proposal", True)):
            s = l.get(key)
            if s and s.get("start_at"):
                out.append({"lead_id": l["id"], "title": title, "code": l.get("booking_code"), "tentative": tentative, "date": s["date"], "time": s["time"],
                            "start_at": s["start_at"], "end_at": s["end_at"]})
    return out


async def blocks(vendor_id: str, lo: str, hi: str) -> list[dict]:
    return await db.vendor_blocks.find({"vendor_id": vendor_id, "date": {"$gte": lo, "$lte": hi}}, {"_id": 0}).sort([("date", 1), ("start", 1)]).to_list(500)


def _overlap(a0: datetime, a1: datetime, b0: datetime, b1: datetime) -> bool:
    return a0 < b1 and b0 < a1


async def open_slots(vendor_id: str, days: int = 14, exclude_lead: str = "") -> Optional[list[dict]]:
    """Free start times per day, or None when the vendor has not set working hours (no restriction)."""
    v = await _vendor(vendor_id)
    wh = v.get("working_hours")
    if not wh:
        return None
    step = int(v.get("slot_mins") or 120)
    now = datetime.now(timezone.utc)
    start_day = now.astimezone(IST_TZ).date()
    jobs = await job_windows(vendor_id, exclude_lead)
    jw = [(datetime.fromisoformat(j["start_at"].replace("Z", "+00:00")), datetime.fromisoformat(j["end_at"].replace("Z", "+00:00"))) for j in jobs]
    lo, hi = start_day.isoformat(), (start_day + timedelta(days=days)).isoformat()
    bl = [(_at(b["date"], b["start"]), _at(b["date"], b["end"])) for b in await blocks(vendor_id, lo, hi)]
    out = []
    for i in range(min(days, HORIZON_DAYS) + 1):
        d = start_day + timedelta(days=i)
        hrs = wh.get(DAYS[d.weekday()])
        if not hrs:
            continue
        t, end = _at(d.isoformat(), hrs[0]), _at(d.isoformat(), hrs[1])
        times = []
        while t + timedelta(minutes=step) <= end:
            t1 = t + timedelta(minutes=step)
            if t >= now + timedelta(hours=1) and not any(_overlap(t, t1, a, b) for a, b in bl + jw):
                times.append(t.strftime("%H:%M"))
            t += timedelta(minutes=step)
        if times:
            out.append({"date": d.isoformat(), "times": times})
    return out


async def slot_ok(vendor_id: str, date_s: str, time_s: str, exclude_lead: str = "") -> bool:
    slots = await open_slots(vendor_id, HORIZON_DAYS, exclude_lead)
    if slots is None:
        return True
    return any(d["date"] == date_s and time_s in d["times"] for d in slots)


# ------------------------------------------------------------------ vendor endpoints
@cal_router.get("/vendor/calendar")
async def my_calendar(days: int = 30, user: dict = Depends(V.vendor_only)):
    vid = user["id"]
    v = await _vendor(vid)
    today = datetime.now(IST_TZ).date()
    lo, hi = today.isoformat(), (today + timedelta(days=min(max(days, 1), 60))).isoformat()
    jobs = [j for j in await job_windows(vid) if lo <= j["date"] <= hi]
    jobs.sort(key=lambda j: j["start_at"])
    return {"working_hours": v.get("working_hours") or None, "slot_mins": int(v.get("slot_mins") or 120), "jobs": jobs, "blocks": await blocks(vid, lo, hi),
            "open_slots": await open_slots(vid, 14)}


@cal_router.put("/vendor/availability")
async def set_availability(body: HoursIn, user: dict = Depends(V.vendor_only)):
    wh = _clean_hours(body.working_hours)
    await db.users.update_one({"id": user["id"]}, {"$set": {"partner.vendor.working_hours": wh, "partner.vendor.slot_mins": body.slot_mins}})
    return {"working_hours": wh, "slot_mins": body.slot_mins}


@cal_router.post("/vendor/calendar/blocks")
async def add_block(body: BlockIn, user: dict = Depends(V.vendor_only)):
    if _at(body.date, body.end) <= _at(body.date, body.start):
        raise HTTPException(400, "The end must be after the start")
    b = {"id": uid(), "vendor_id": user["id"], "date": body.date, "start": body.start, "end": body.end, "note": body.note.strip(), "source": "vendor", "created_at": now_iso()}
    await db.vendor_blocks.insert_one(dict(b))
    clash = [j for j in await job_windows(user["id"]) if j["date"] == body.date
             and _overlap(_at(body.date, body.start), _at(body.date, body.end), datetime.fromisoformat(j["start_at"].replace("Z", "+00:00")), datetime.fromisoformat(j["end_at"].replace("Z", "+00:00")))]
    b.pop("_id", None)
    return {"block": b, "clashes_with_tezhelp_jobs": [{"lead_id": j["lead_id"], "title": j["title"], "time": j["time"]} for j in clash]}


@cal_router.delete("/vendor/calendar/blocks/{bid}")
async def remove_block(bid: str, user: dict = Depends(V.vendor_only)):
    res = await db.vendor_blocks.delete_one({"id": bid, "vendor_id": user["id"]})
    if not res.deleted_count:
        raise HTTPException(404, "Block not found")
    return {"ok": True}


# ------------------------------------------------------------------ customer endpoint
@cal_router.get("/te/jobs/{lid}/slots")
async def job_slots(lid: str, days: int = 14, user: dict = Depends(current_user)):
    lead = await V._my_job(lid, user)
    s = await open_slots(lead["vendor_id"], min(max(days, 1), HORIZON_DAYS), exclude_lead=lid)
    return {"restricted": s is not None, "days": s or []}
