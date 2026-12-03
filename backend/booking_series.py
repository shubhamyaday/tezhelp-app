"""Repeat bookings (weekly / every two weeks).

Booking the first visit works exactly as before (one slot, one payment). A repeat choice also creates a *series*; each
following visit is only PROPOSED (same weekday and time where possible) a few days ahead. The customer reviews and books it
through the normal booking flow, so nothing is booked or charged without them and membership visits are counted normally.
If no slot is free, the proposal becomes a scheduling task instead of a blind booking.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

try:
    from backend import core as C
except ModuleNotFoundError:  # pragma: no cover
    import core as C  # type: ignore

log = logging.getLogger("series")
FREQUENCIES = {"once": None, "weekly": 7, "biweekly": 14}
LABELS = {"once": "Just once", "weekly": "Every week", "biweekly": "Every 2 weeks"}
PER_MONTH = {"weekly": 4, "biweekly": 2}
LEAD_DAYS = 7
OPEN = ("proposed", "needs_scheduling")
series_router = APIRouter(prefix="/api/bookings/series")


def recurring_info(freq: str) -> Optional[dict]:
    if freq == "once":
        return None
    return {"frequency": freq, "label": LABELS[freq], "visits_per_month": PER_MONTH[freq],
            "note": f"About {PER_MONTH[freq]} visits a month. We'll suggest each next visit a few days ahead for you to confirm; "
                    "you pay per visit and can stop anytime."}


async def create_pending(user: dict, b_body, booking: dict, freq: str) -> str:
    s = {"id": C.uid(), "user_id": user["id"], "household_id": booking["household_id"], "service_id": booking["service_id"],
         "service_name": booking["service_name"], "addons": [a.model_dump() for a in b_body.addons], "units": b_body.units,
         "frequency": freq, "interval_days": FREQUENCIES[freq], "slot": booking["slot"], "last_date": booking["date"],
         "first_booking_id": booking["id"], "status": "pending", "created_at": C.now_iso()}
    await C.db.booking_series.insert_one(s)
    return s["id"]


async def activate_for(booking: dict) -> None:
    sid = booking.get("series_id")
    if sid:
        await C.db.booking_series.update_one({"id": sid, "status": "pending"}, {"$set": {"status": "active", "activated_at": C.now_iso()}})


async def link_occurrence(user: dict, series_id: str, booking_date: str) -> None:
    s = await C.db.booking_series.find_one({"id": series_id, "user_id": user["id"], "status": "active"}, {"_id": 0})
    if not s:
        raise HTTPException(404, "That repeat plan is no longer active")
    if booking_date > s["last_date"]:
        await C.db.booking_series.update_one({"id": series_id}, {"$set": {"last_date": booking_date}})
    await C.db.home_visit_tasks.update_many({"series_id": series_id, "status": {"$in": list(OPEN)}}, {"$set": {"status": "booked"}})


async def skip_occurrence(series_id: str) -> None:
    s = await C.db.booking_series.find_one({"id": series_id, "status": "active"}, {"_id": 0})
    if s:
        nxt = (date.fromisoformat(s["last_date"]) + timedelta(days=s["interval_days"])).isoformat()
        await C.db.booking_series.update_one({"id": series_id}, {"$set": {"last_date": nxt}})


async def propose_series_visits(today: date | None = None) -> int:
    today = today or C.today_ist()
    made = 0
    async for s in C.db.booking_series.find({"status": "active"}, {"_id": 0}):
        live = await C.db.bookings.count_documents({"series_id": s["id"], "status": {"$nin": ["pending_payment", "expired", "cancelled"]}})
        if not live:
            await C.db.booking_series.update_one({"id": s["id"]}, {"$set": {"status": "stopped", "stopped_reason": "first visit not completed"}})
            continue
        if await C.db.home_visit_tasks.find_one({"series_id": s["id"], "status": {"$in": list(OPEN)}}):
            continue
        target = max(date.fromisoformat(s["last_date"]) + timedelta(days=s["interval_days"]), today + timedelta(days=1))
        if (target - today).days > LEAD_DAYS:
            continue
        svc = await C.db.services.find_one({"id": s["service_id"], "active": True}, {"_id": 0})
        if not svc:
            continue
        mem = await C.active_membership(s["user_id"])
        avail = {d["date"]: [x["time"] for x in d["slots"]] for d in await C.availability(svc, member=bool(mem and mem["status"] == "active"))}
        day = slot = None
        for i in range(0, 4):
            dd = (target + timedelta(days=i)).isoformat()
            times = avail.get(dd) or []
            if times:
                day, slot = dd, (s["slot"] if s["slot"] in times else times[0])
                break
        base = f"/booking/{s['service_id']}?series={s['id']}"
        task = {"id": C.uid(), "household_id": s["household_id"], "user_id": s["user_id"], "kind": "series_visit", "series_id": s["id"],
                "title": f"{s['service_name']} ({LABELS[s['frequency']].lower()})", "service_id": s["service_id"], "created_at": C.now_iso(),
                "status": "proposed" if day else "needs_scheduling", "date": day, "slot": slot,
                "book_link": f"{base}&date={day}&slot={slot}" if day else None}
        await C.db.home_visit_tasks.insert_one(dict(task))
        made += 1
        if day:
            await C.notify(s["user_id"], "booking_reminder", "Your next visit is ready to confirm",
                           f"{s['service_name']} on {day} at {slot}. Review and book in My Home.", "/my-home", dedupe=f"series:{s['id']}:{day}")
    return made


@series_router.get("")
async def my_series(user: dict = Depends(C.current_user)):
    return await C.db.booking_series.find({"user_id": user["id"], "status": "active"}, {"_id": 0}).sort("created_at", -1).to_list(20)


@series_router.get("/{sid}")
async def get_series(sid: str, user: dict = Depends(C.current_user)):
    s = await C.db.booking_series.find_one({"id": sid, "user_id": user["id"]}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Not found")
    return s


@series_router.post("/{sid}/stop")
async def stop_series(sid: str, user: dict = Depends(C.current_user)):
    r = await C.db.booking_series.update_one({"id": sid, "user_id": user["id"], "status": {"$in": ["active", "pending"]}},
                                             {"$set": {"status": "stopped", "stopped_reason": "customer", "stopped_at": C.now_iso()}})
    if not r.modified_count:
        raise HTTPException(404, "Not found")
    await C.db.home_visit_tasks.update_many({"series_id": sid, "status": {"$in": list(OPEN)}}, {"$set": {"status": "dismissed"}})
    return {"ok": True}
