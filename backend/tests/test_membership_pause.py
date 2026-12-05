"""Members can pause up to 30 days; the paused days are added to their validity."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "mp_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import timedelta

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import core as C
import membership_engine as ME
import membership_pause as MP

pytestmark = pytest.mark.asyncio
T = C.today_ist()


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["mp_test"]
    C.db = MP.db = ME.db = d
    await d.users.insert_one({"id": "u1", "name": "A"})
    await d.memberships.insert_one({"id": "m1", "user_id": "u1", "status": "active", "start_date": (T - timedelta(days=10)).isoformat(),
                                    "end_date": (T + timedelta(days=20)).isoformat(), "plan_snapshot": {"name": "Premium"}, "visits_total": 2})
    return d


async def get(db):
    return await db.memberships.find_one({"id": "m1"}, {"_id": 0})


async def test_pause_then_resume_early_adds_only_the_days_actually_paused(db):
    await MP.start_pause(await get(db), 30, "customer")
    m = await get(db)
    assert m["status"] == "paused" and m["pause"]["days"] == 30
    await db.memberships.update_one({"id": "m1"}, {"$set": {"pause.from": (T - timedelta(days=12)).isoformat(), "pauses.0.from": (T - timedelta(days=12)).isoformat()}})
    await MP.end_pause(await get(db), "customer")
    m = await get(db)
    assert m["status"] == "active" and "pause" not in m
    assert m["end_date"] == (T + timedelta(days=32)).isoformat() and m["pause_shift_days"] == 12


async def test_auto_resume_on_last_day_adds_full_period(db):
    await MP.start_pause(await get(db), 5, "customer")
    await db.memberships.update_one({"id": "m1"}, {"$set": {"pause.from": (T - timedelta(days=5)).isoformat(), "pause.until": T.isoformat(), "pauses.0.from": (T - timedelta(days=5)).isoformat()}})
    assert await MP.auto_resume_due() == 1
    m = await get(db)
    assert m["status"] == "active" and m["end_date"] == (T + timedelta(days=25)).isoformat()


async def test_cap_is_30_days_in_a_year_and_visits_in_window_block_it(db):
    with pytest.raises(Exception):
        MP.PauseIn(days=31)   # the request schema rejects more than 30
    await MP.start_pause(await get(db), 20, "customer")
    await db.memberships.update_one({"id": "m1"}, {"$set": {"status": "active"}})
    with pytest.raises(HTTPException) as e:
        await MP.start_pause(await get(db), 15, "customer")
    assert e.value.status_code == 400 and "10 days left" in e.value.detail
    await MP.start_pause(await get(db), 10, "customer")   # exactly what is left is fine


async def test_cannot_pause_over_a_booked_covered_visit(db):
    await db.bookings.insert_one({"id": "b1", "membership_id": "m1", "covered": True, "date": (T + timedelta(days=3)).isoformat(), "slot": "10:00", "status": "confirmed", "code": "X"})
    with pytest.raises(HTTPException) as e:
        await MP.start_pause(await get(db), 7, "customer")
    assert e.value.status_code == 409
    await MP.start_pause(await get(db), 2, "customer")   # a short pause that ends before the visit is fine


async def test_autopay_is_paused_and_resumed(db):
    calls = []

    class Sub:
        def pause(self, sid, p): calls.append(("pause", sid))
        def resume(self, sid, p): calls.append(("resume", sid))

    class RZ:
        subscription = Sub()

    ME.razorpay_client = MP.razorpay_client = lambda: RZ()
    await db.memberships.update_one({"id": "m1"}, {"$set": {"autopay": {"subscription_id": "sub_1", "status": "active"}}})
    await MP.start_pause(await get(db), 3, "customer")
    await MP.end_pause(await get(db), "customer")
    assert calls == [("pause", "sub_1"), ("resume", "sub_1")]


async def test_autopay_failure_leaves_membership_active(db):
    class Sub:
        def pause(self, *a): raise RuntimeError("down")

    class RZ:
        subscription = Sub()

    MP.razorpay_client = lambda: RZ()
    await db.memberships.update_one({"id": "m1"}, {"$set": {"autopay": {"subscription_id": "sub_1", "status": "active"}}})
    with pytest.raises(HTTPException) as e:
        await MP.start_pause(await get(db), 3, "customer")
    assert e.value.status_code == 502 and (await get(db))["status"] == "active"
