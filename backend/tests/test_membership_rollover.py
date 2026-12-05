"""Unused visits are set per plan: use it or lose it (0), or carry over up to N."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "ro_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import timedelta

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core as C
import membership_rollover as RO

pytestmark = pytest.mark.asyncio
T = C.today_ist()


async def make(db, cap, end_in):
    await db.memberships.insert_one({"id": "m1", "user_id": "u1", "status": "active", "start_date": (T - timedelta(days=25)).isoformat(), "end_date": (T + timedelta(days=end_in)).isoformat(),
                                     "plan_snapshot": {"name": "P", "rollover_cap": cap}, "visits_total": 8,
                                     "entitlements": [{"service_id": "bath", "name": "Bath", "units_per_visit": 1, "visits_per_month": 4, "visits_total": 8}]})
    await db.bookings.insert_one({"id": "b1", "membership_id": "m1", "service_id": "bath", "covered": True, "status": "completed", "date": (T - timedelta(days=10)).isoformat(), "slot": "10:00"})


async def remaining(db):
    return (await C.membership_view(await db.memberships.find_one({"id": "m1"}, {"_id": 0})))["entitlements"][0]["visits_remaining"]


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["ro_test"]
    C.db = RO.db = d
    return d


async def test_use_it_or_lose_it_when_renewed_after_the_period_ended(db):
    await make(db, 0, -2)                          # period ended 2 days ago, 7 of 8 visits unused... 1 used, 7 left
    m = await db.memberships.find_one({"id": "m1"}, {"_id": 0})
    await db.memberships.update_one({"id": "m1"}, {"$set": {"entitlements.0.visits_total": 12, "visits_total": 12}})   # the renewal adds 4
    await RO.record_renewal(m, {"bath": 4})
    assert await remaining(db) == 4                # only the fresh 4 survive
    assert "rollover_due" not in await db.memberships.find_one({"id": "m1"})


async def test_cap_keeps_up_to_n_unused_visits(db):
    await make(db, 2, -1)
    m = await db.memberships.find_one({"id": "m1"}, {"_id": 0})
    await db.memberships.update_one({"id": "m1"}, {"$set": {"entitlements.0.visits_total": 12, "visits_total": 12}})
    await RO.record_renewal(m, {"bath": 4})
    assert await remaining(db) == 4 + 2


async def test_early_renewal_waits_until_the_period_really_ends(db):
    await make(db, 0, 3)                           # renewed 3 days before it ends
    m = await db.memberships.find_one({"id": "m1"}, {"_id": 0})
    await db.memberships.update_one({"id": "m1"}, {"$set": {"entitlements.0.visits_total": 12, "visits_total": 12}})
    await RO.record_renewal(m, {"bath": 4})
    assert await remaining(db) == 11               # nothing is taken away while the member still has days left
    await db.memberships.update_one({"id": "m1"}, {"$set": {"rollover_due.at": (T - timedelta(days=1)).isoformat()}})   # time passes
    assert await RO.settle_due() == 1
    assert await remaining(db) == 4


async def test_used_visits_are_never_touched(db):
    await make(db, 0, -1)
    await db.bookings.insert_many([{"id": f"x{i}", "membership_id": "m1", "service_id": "bath", "covered": True, "status": "completed", "date": T.isoformat(), "slot": "10:00"} for i in range(6)])
    m = await db.memberships.find_one({"id": "m1"}, {"_id": 0})
    await db.memberships.update_one({"id": "m1"}, {"$set": {"entitlements.0.visits_total": 12, "visits_total": 12}})
    await RO.record_renewal(m, {"bath": 4})
    assert await remaining(db) == 4 and (await db.bookings.count_documents({"membership_id": "m1"})) == 7
