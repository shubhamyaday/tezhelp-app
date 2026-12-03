"""Capacity: travel gap after each job, a daily sell target, and a partner held for a customer at booking time so a paid booking always has someone."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import asyncio
from datetime import timedelta

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import admin as AD
import core
import partners as PT

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "adm", "name": "Ops", "role": "admin"}
WEEK = {str(d): {"on": True, "start": "09:00", "end": "18:00"} for d in range(7)}      # 9 hours = 540 minutes
SVC = {"id": "s1", "name": "Bathroom Care", "category": "Bathroom", "duration_mins": 60, "active": True, "slot_capacity": 0}


def day(n=3):
    return (core.today_ist() + timedelta(days=n)).isoformat()


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, PT, AD):
        m.db = d
    await d.services.insert_one(dict(SVC))
    await d.settings.insert_one({**core.DEFAULT_SETTINGS, "slot_times": ["09:00", "10:30", "12:00", "13:30", "15:00", "16:30"], "min_lead_hours": 0,
                                 "booking_days_ahead": 7, "travel_buffer_mins": 30, "sell_target_pct": 100, "member_reserved_partners": 0, "member_reserve_pct": 0})
    return d


async def partner(d, pid="p1", name="Ravi", **pp):
    await d.users.insert_one({"id": pid, "name": name, "role": "partner", "status": "active", "mobile": pid,
                              "partner": {"type": "human", "engagement": "part_time", "categories": ["Bathroom"], "weekly": WEEK, "online": True, "leave_dates": [], **pp}})
    return await d.users.find_one({"id": pid}, {"_id": 0})


async def job(d, bid, slot, pid="p1", ds=None, status="confirmed", **kw):
    await d.bookings.insert_one({"id": bid, "code": bid, "service_id": "s1", "service_name": "Bathroom Care", "date": ds or day(), "slot": slot, "duration_mins": 60,
                                 "status": status, "assigned_to": pid, "created_at": core.now_iso(), "history": [], "household_snapshot": {}, **kw})


async def offered(d, ds=None):
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    for x in await core.availability(svc):
        if x["date"] == (ds or day()):
            return [s["time"] for s in x["slots"]]
    return []


async def settings(d, **kw):
    await d.settings.update_one({"id": "global"}, {"$set": kw})


async def test_travel_gap_stops_back_to_back_jobs(d):
    await partner(d)
    await job(d, "b1", "09:00")                                    # 09:00-10:00, then 30 minutes of travel
    assert "10:30" in await offered(d)
    await settings(d, travel_buffer_mins=60)
    assert "10:30" not in await offered(d) and "12:00" in await offered(d)
    await settings(d, travel_buffer_mins=0)
    assert "10:30" in await offered(d)


async def test_gap_applies_before_a_job_too(d):
    await partner(d)
    await job(d, "b1", "12:00")                                    # a 10:30 visit would end at 11:30, only 30 min before; with a 60 min gap it clashes
    await settings(d, travel_buffer_mins=60)
    assert "10:30" not in await offered(d)
    await settings(d, travel_buffer_mins=30)
    assert "10:30" in await offered(d)


async def test_sell_target_closes_the_day_when_enough_is_sold(d):
    await partner(d)                                               # 540 minutes of work; each job takes 60 + 30 = 90
    await settings(d, sell_target_pct=50)                           # sell at most 270 minutes = 3 jobs
    await job(d, "b1", "09:00")
    await job(d, "b2", "12:00")
    assert set(await offered(d)) == {"10:30", "13:30", "15:00", "16:30"}
    await job(d, "b3", "15:00")
    assert await offered(d) == []                                  # 3 jobs sold = the target, the rest stays free
    await settings(d, sell_target_pct=100)
    assert await offered(d)


async def test_a_small_team_is_never_closed_outright(d):
    await partner(d)
    await settings(d, sell_target_pct=10)                           # 10% of 540 is less than one job
    assert await offered(d)                                         # still sells one visit


async def test_target_counts_only_this_category_and_unassigned_jobs(d):
    await partner(d)
    await d.services.insert_one({"id": "s2", "name": "Kitchen", "category": "Kitchen", "duration_mins": 60, "active": True})
    await settings(d, sell_target_pct=20)                           # 108 minutes: one job
    await job(d, "k1", "09:00", pid="other-partner", service_id="s2")  # another category's job does not use this category's time
    assert await offered(d)
    await job(d, "b1", "12:00")
    assert await offered(d) == []


async def test_reserved_booking_holds_the_partner_and_the_second_customer_is_refused(d):
    await partner(d)
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    b1 = {"id": "n1", "code": "N1", "service_id": "s1", "date": day(), "slot": "10:30", "duration_mins": 60, "status": "pending_payment", "created_at": core.now_iso(), "assigned_to": ""}
    base = dict(b1)
    await core.insert_reserved(b1, svc)
    saved = await d.bookings.find_one({"id": "n1"})
    assert saved["assigned_to"] == "p1" and saved["reserved"] is True
    b2 = {**base, "id": "n2", "code": "N2", "slot": "10:30", "created_at": core.now_iso()}
    with pytest.raises(HTTPException) as e:
        await core.insert_reserved(b2, svc)
    assert e.value.status_code == 409 and await d.bookings.count_documents({"id": "n2"}) == 0
    b3 = {**base, "id": "n3", "code": "N3", "slot": "15:00"}          # a different window is fine
    await core.insert_reserved(b3, svc)
    assert (await d.bookings.find_one({"id": "n3"}))["assigned_to"] == "p1"


async def test_two_customers_racing_for_the_last_partner_only_one_gets_them(d):
    await partner(d)
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    mk = lambda i: {"id": f"r{i}", "code": f"R{i}", "service_id": "s1", "date": day(), "slot": "12:00", "duration_mins": 60, "status": "pending_payment", "created_at": core.now_iso(), "assigned_to": ""}
    res = await asyncio.gather(core.insert_reserved(mk(1), svc), core.insert_reserved(mk(2), svc), return_exceptions=True)
    assert sum(1 for r in res if r is None) == 1 and sum(1 for r in res if isinstance(r, HTTPException)) == 1
    assert await d.bookings.count_documents({"slot": "12:00", "assigned_to": "p1"}) == 1


async def test_second_partner_is_used_when_the_first_is_held(d):
    await partner(d)
    await partner(d, "p2", "Sunil")
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    got = []
    for i in range(3):
        b = {"id": f"m{i}", "code": f"M{i}", "service_id": "s1", "date": day(), "slot": "12:00", "duration_mins": 60, "status": "pending_payment", "created_at": core.now_iso(), "assigned_to": ""}
        try:
            await core.insert_reserved(b, svc)
            got.append(b["assigned_to"])
        except HTTPException:
            got.append(None)
    assert sorted(g for g in got if g) == ["p1", "p2"] and got[2] is None


async def test_no_partners_set_up_books_as_before(d):
    await d.users.delete_many({})
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    b = {"id": "z1", "code": "Z1", "service_id": "s1", "date": day(), "slot": "12:00", "duration_mins": 60, "status": "pending_payment", "created_at": core.now_iso(), "assigned_to": ""}
    await core.insert_reserved(b, svc)
    assert (await d.bookings.find_one({"id": "z1"}))["assigned_to"] == "" and "reserved" not in await d.bookings.find_one({"id": "z1"})


async def test_the_lock_is_exclusive_and_a_stale_one_expires(d):
    async with core.partner_lock("p1", day()) as a:
        assert a is True
        async with core.partner_lock("p1", day(), wait=0.15) as b:
            assert b is False
        async with core.partner_lock("p2", day(), wait=0.15) as c:      # another partner is not blocked
            assert c is True
    async with core.partner_lock("p1", day()) as a:                     # released after use
        assert a is True
    await d.slot_locks.insert_one({"_id": f"p9:{day()}", "at": (core.now() - timedelta(minutes=5)).isoformat()})
    async with core.partner_lock("p9", day(), wait=0.15) as s:
        assert s is True


async def test_a_pending_hold_counts_against_the_partner_and_expiry_releases_them(d):
    await partner(d)
    old = (core.now() - timedelta(minutes=40)).isoformat()
    await job(d, "h1", "12:00", status="pending_payment", reserved=True)
    assert "12:00" not in await offered(d)                          # unpaid but within its 15 minutes: still held
    await d.bookings.update_one({"id": "h1"}, {"$set": {"created_at": old}})
    assert "12:00" in await offered(d)                              # hold ran out
    await core.expire_stale_pending()
    h = await d.bookings.find_one({"id": "h1"})
    assert h["status"] == "expired" and h["assigned_to"] == "" and h["reserved"] is False


async def test_payment_hands_a_reserved_job_to_its_partner_who_must_accept(d):
    await partner(d)
    await job(d, "c1", "12:00", reserved=True, service_name="Bathroom Care")
    b = await d.bookings.find_one({"id": "c1"}, {"_id": 0})
    await PT.auto_assign(b)
    s = await d.bookings.find_one({"id": "c1"})
    assert s["assigned_to"] == "p1" and "reserved" not in s and s["partner_ack"]["status"] == "pending" and s["progress"] == "assigned"
    again = await d.bookings.count_documents({"history.event": {"$regex": "held at booking"}})
    await PT.auto_assign(await d.bookings.find_one({"id": "c1"}, {"_id": 0}))    # running it twice changes nothing
    assert again == 1 and len((await d.bookings.find_one({"id": "c1"}))["history"]) == 1


async def test_partner_lost_between_hold_and_payment_is_replaced_or_flagged(d):
    await partner(d)
    await partner(d, "p2", "Sunil")
    await job(d, "c1", "12:00", reserved=True)
    await d.users.update_one({"id": "p1"}, {"$set": {"status": "inactive"}})
    await PT.auto_assign(await d.bookings.find_one({"id": "c1"}, {"_id": 0}))
    assert (await d.bookings.find_one({"id": "c1"}))["assigned_to"] == "p2"
    await job(d, "c2", "15:00", reserved=True, pid="p2")
    await d.users.update_one({"id": "p2"}, {"$set": {"status": "inactive"}})
    await PT.auto_assign(await d.bookings.find_one({"id": "c2"}, {"_id": 0}))
    x = await d.bookings.find_one({"id": "c2"})
    assert x["assigned_to"] == "" and x["needs_admin"] is True and "no partner" in x["needs_admin_reason"].lower()


async def test_paid_but_nobody_free_is_flagged_for_the_admin(d):
    await job(d, "c3", "12:00", pid="")                              # no partners exist
    await PT.auto_assign(await d.bookings.find_one({"id": "c3"}, {"_id": 0}))
    assert (await d.bookings.find_one({"id": "c3"}))["needs_admin"] is True


async def test_admin_settings_are_validated(d):
    await d.users.insert_one({"id": "adm", "name": "Ops", "role": "admin"})
    for k, bad in (("sell_target_pct", 5), ("sell_target_pct", 101), ("travel_buffer_mins", -1), ("travel_buffer_mins", 999), ("sell_target_pct", "abc")):
        with pytest.raises(HTTPException) as e:
            await AD.settings_put({k: bad}, ADMIN)
        assert e.value.status_code == 400
    r = await AD.settings_put({"sell_target_pct": "85", "travel_buffer_mins": 45}, ADMIN)
    assert r["sell_target_pct"] == 85 and r["travel_buffer_mins"] == 45
