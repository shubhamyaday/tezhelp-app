"""Members first, and a steadier mix of full-time and part-time partners: members' visits are never refused for lack of a partner, full-time partners are
given work first, and part-timers are used only with notice, with a strict record, and must accept quickly."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import timedelta

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core
import partners as PT

pytestmark = pytest.mark.asyncio
WEEK = {str(d): {"on": True, "start": "09:00", "end": "18:00"} for d in range(7)}
SVC = {"id": "s1", "name": "Bathroom Care", "category": "Bathroom", "duration_mins": 60, "active": True, "slot_capacity": 0}


def day(n=3):
    return (core.today_ist() + timedelta(days=n)).isoformat()


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = PT.db = d
    PT.notify = _quiet
    await d.services.insert_one(dict(SVC))
    await d.settings.insert_one({**core.DEFAULT_SETTINGS, "slot_times": ["09:00", "10:30", "12:00", "13:30", "15:00", "16:30"], "min_lead_hours": 0,
                                 "booking_days_ahead": 7, "travel_buffer_mins": 0, "sell_target_pct": 100, "member_reserve_pct": 0})
    return d


async def _quiet(*a, **k):
    return None


async def partner(d, pid, engagement="full_time", name=None, **pp):
    await d.users.insert_one({"id": pid, "name": name or pid, "role": "partner", "status": "active", "mobile": pid,
                              "partner": {"type": "human", "engagement": engagement, "categories": ["Bathroom"], "weekly": WEEK, "online": True, "leave_dates": [], **pp}})
    return await d.users.find_one({"id": pid}, {"_id": 0})


async def job(d, bid, slot, pid="", ds=None, status="confirmed", **kw):
    await d.bookings.insert_one({"id": bid, "code": bid, "service_id": "s1", "service_name": "Bathroom Care", "date": ds or day(), "slot": slot, "duration_mins": 60,
                                 "status": status, "assigned_to": pid, "created_at": core.now_iso(), "history": [], "household_snapshot": {}, **kw})
    return await d.bookings.find_one({"id": bid}, {"_id": 0})


async def offered(d, member, ds=None):
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    for x in await core.availability(svc, member=member):
        if x["date"] == (ds or day()):
            return [s["time"] for s in x["slots"]]
    return []


async def cfg(d, **kw):
    await d.settings.update_one({"id": "global"}, {"$set": kw})


# ---------------------------------------------------------------- full-time first, part-time with care
async def test_full_time_partner_is_chosen_over_an_idle_part_timer(d):
    await partner(d, "ft"); await partner(d, "pt", "part_time")
    await job(d, "busy", "09:00", "ft")                           # the full-timer already has a job today: the old rules would have preferred the idle part-timer
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    p = await core.pick_partner(svc, day(), "12:00", "")
    assert p["id"] == "ft" and any("full-time" in w for w in p["_why"])


async def test_part_timers_only_get_jobs_with_enough_notice(d):
    await partner(d, "pt", "part_time")
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    soon = (core.today_ist() + timedelta(days=1)).isoformat()                 # inside 24 hours, whatever the time of day
    far = day(4)
    assert await core.pick_partner(svc, far, "12:00", "") is not None
    await cfg(d, part_time_lead_hours=240)
    assert await core.pick_partner(svc, far, "12:00", "") is None
    assert "12:00" not in await offered(d, member=False, ds=far)               # and the slot is not offered at all, so nobody is sold a part-timer-only job


async def test_a_part_timer_with_repeat_no_shows_gets_nothing_until_cleared(d):
    await partner(d, "pt", "part_time"); await partner(d, "ft")
    for i in range(2):
        await job(d, f"ns{i}", "09:00", "pt", ds=(core.today_ist() - timedelta(days=5 + i)).isoformat(), status="completed", palerts={"no_show_flag": 1})
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    assert (await core.pick_partner(svc, day(), "12:00", "", skip={"ft"})) is None          # blocked even when nobody else is free
    await cfg(d, part_time_block_no_shows=0)
    assert (await core.pick_partner(svc, day(), "12:00", "", skip={"ft"}))["id"] == "pt"


async def test_part_timer_penalties_are_heavier_than_full_time(d):
    pt, ft = await partner(d, "pt", "part_time"), await partner(d, "ft")
    rec = {"done": 0, "no_show": 1, "late": 1, "decline": 0, "ratings": []}
    c = await core.get_settings()
    s_pt, _ = core.score_partner(pt, [], "12:00", 60, ("", ""), rec, {**c, "full_time_bonus": 0})
    s_ft, _ = core.score_partner(ft, [], "12:00", 60, ("", ""), rec, {**c, "full_time_bonus": 0})
    assert s_ft - s_pt == pytest.approx(40 - 20, abs=0.01) or s_ft > s_pt          # (15+5 lost) against (30+10 lost)
    assert s_pt == 100 - (30 + 10)


# ---------------------------------------------------------------- members first
async def test_one_partner_is_always_held_back_for_members(d):
    await partner(d, "a"); await partner(d, "b")
    await job(d, "x", "12:00", "a")                                # a is busy at 12:00, b is the last free partner
    assert "12:00" not in await offered(d, member=False)           # regular customers can't take the last one
    assert "12:00" in await offered(d, member=True)                # members can
    await cfg(d, member_reserved_partners=0)
    assert "12:00" in await offered(d, member=False)


async def test_a_share_of_each_day_is_never_sold_to_regular_customers(d):
    await partner(d, "a")
    await cfg(d, member_reserve_pct=50, member_reserved_partners=0)
    for i, slot in enumerate(["09:00", "10:30", "12:00", "13:30"]):             # 4 hours of a 9 hour day = 44% sold
        await job(d, f"j{i}", slot, "a")
    assert "15:00" not in await offered(d, member=False)           # one more hour would pass the 50% regular limit
    assert "15:00" in await offered(d, member=True)


async def test_regular_customers_cannot_take_the_last_partner_at_reservation_time(d):
    await partner(d, "a"); await partner(d, "b")
    await job(d, "x", "12:00", "a")
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    with pytest.raises(Exception):
        await core.insert_reserved({"id": "reg", "date": day(), "slot": "12:00", "duration_mins": 60, "household_snapshot": {}}, svc)
    m = {"id": "mem", "date": day(), "slot": "12:00", "duration_mins": 60, "household_snapshot": {}, "is_member": True}
    await core.insert_reserved(m, svc)
    assert (await d.bookings.find_one({"id": "mem"}))["assigned_to"] == "b"


async def test_members_prefer_reliable_partners_over_part_timers(d):
    await partner(d, "pt", "part_time"); await partner(d, "ft")
    await job(d, "x", "09:00", "ft"); await job(d, "y", "10:30", "ft")
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    assert (await core.pick_partner(svc, day(), "13:30", "", member=True))["id"] == "ft"


async def test_a_member_visit_moves_a_regular_job_to_another_partner_to_make_room(d):
    late = {str(i): {"on": True, "start": "12:30", "end": "18:00"} for i in range(7)}
    await partner(d, "a"); await partner(d, "c", weekly=late)       # c starts at 12:30, so c cannot take the member's 12:00 visit
    await job(d, "reg1", "12:30", "a")                              # but a's regular job at 12:30 is in the way of it, and c can do that one
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    mem = await job(d, "mem", "12:00", "", is_member=True)
    got = await PT.make_room_for_member(mem, svc)
    assert got["id"] == "a" and mem["made_room"] is True
    assert (await d.bookings.find_one({"id": "reg1"}))["assigned_to"] == "c"           # same time for the customer, a different partner


async def test_an_unavoidable_gap_is_raised_to_admin_as_a_member_emergency(d):
    await partner(d, "a")
    await job(d, "reg", "12:00", "a")                               # the only partner, busy with a regular job nobody else can take
    mem = await job(d, "mem", "12:00", "", is_member=True)
    await PT.auto_assign(mem)
    row = await d.bookings.find_one({"id": "mem"})
    assert row["assigned_to"] == "" and row["needs_admin"] and row["needs_admin_reason"].startswith("MEMBER")


async def test_members_jobs_are_never_moved_for_other_members(d):
    await partner(d, "a"); await partner(d, "c")
    await job(d, "m1", "12:00", "a", is_member=True)
    await job(d, "cb", "12:00", "c")                                # c busy with a regular job that has no other home
    mem = await job(d, "m2", "12:00", "", is_member=True)
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    got = await PT.make_room_for_member(mem, svc)
    assert (await d.bookings.find_one({"id": "m1"}))["assigned_to"] == "a"
    assert got is None or got["id"] == "c"


# ---------------------------------------------------------------- part-timer acceptance
async def test_part_timer_who_does_not_accept_in_time_loses_the_job(d):
    await partner(d, "pt", "part_time"); await partner(d, "ft")
    old = (core.now() - timedelta(minutes=45)).isoformat()
    await job(d, "j", "12:00", "pt", partner_ack={"status": "pending", "asked_at": old}, progress="assigned", ds=day(4))
    assert await PT.ack_scan() == 1
    row = await d.bookings.find_one({"id": "j"})
    assert row["assigned_to"] == "ft" and "pt" in row["declined_by"]


async def test_full_time_partners_are_not_timed_out_and_recent_requests_are_left_alone(d):
    await partner(d, "ft1"); await partner(d, "ft2"); await partner(d, "pt", "part_time")
    old = (core.now() - timedelta(minutes=45)).isoformat()
    await job(d, "full", "12:00", "ft1", partner_ack={"status": "pending", "asked_at": old}, ds=day(4))
    await job(d, "fresh", "12:00", "pt", partner_ack={"status": "pending", "asked_at": core.now_iso()}, ds=day(4))
    assert await PT.ack_scan() == 0
    await cfg(d, part_time_accept_mins=0)
    await job(d, "stale", "13:30", "pt", partner_ack={"status": "pending", "asked_at": old}, ds=day(4))
    assert await PT.ack_scan() == 0                                  # switched off
