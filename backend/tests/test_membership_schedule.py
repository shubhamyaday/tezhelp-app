"""Members can schedule "every Saturday at 2 PM"; visits are spaced by plan frequency, never all at once."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "ms_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import timedelta

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import core as C
import home_plan as HP
import membership_schedule as MS
import server as S

pytestmark = pytest.mark.asyncio
T = C.today_ist()
USER = {"id": "u1", "name": "Asha", "mobile": "9000000001"}


def next_weekday(wd: int, after: int = 1):
    d = T + timedelta(days=after)
    return d + timedelta(days=(wd - d.weekday()) % 7)


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["ms_test"]
    import sys
    for mod in list(sys.modules.values()):          # every backend module that holds its own db handle
        if getattr(mod, "__file__", "") and os.path.dirname(os.path.abspath(mod.__file__)) == os.path.dirname(os.path.abspath(C.__file__)) and hasattr(mod, "db"):
            mod.db = d
    await d.users.insert_one(dict(USER))
    await d.services.insert_one({"id": "bath", "name": "Bathroom Care", "price": 400, "member_price": 350, "gst_rate": 18, "unit_label": "bathroom", "active": True,
                                 "one_time_enabled": True, "min_units": 1, "max_units": 5, "duration_mins": 60})
    await d.households.insert_one({"id": "h1", "user_id": "u1", "name": "Home"})
    plan = {"name": "Premium", "included_service_ids": ["bath"], "household_bound": True}
    await d.memberships.insert_one({"id": "m1", "user_id": "u1", "status": "active", "household_id": "h1", "start_date": T.isoformat(), "end_date": (T + timedelta(days=90)).isoformat(),
                                    "plan_snapshot": plan, "visits_total": 8, "entitlements": [{"service_id": "bath", "name": "Bathroom Care", "units_per_visit": 2, "visits_per_month": 4, "visits_total": 8}]})
    return d


async def book(db, date_, slot="10:00", status="confirmed"):
    await db.bookings.insert_one({"id": f"b-{date_}", "membership_id": "m1", "service_id": "bath", "covered": True, "date": date_, "slot": slot, "status": status, "user_id": "u1", "total": 0})


def test_gap_by_frequency():
    assert [MS.min_gap_days(v) for v in (4, 2, 3, 1, 0.5)] == [7, 14, 9, 0, 0]


async def test_weekly_plan_blocks_a_second_covered_visit_inside_a_week(db):
    m = await db.memberships.find_one({"id": "m1"}, {"_id": 0})
    d0 = T + timedelta(days=3)
    await book(db, d0.isoformat())
    assert await MS.gap_conflict(m, "bath", 4, (d0 + timedelta(days=3)).isoformat()) == (d0 + timedelta(days=7)).isoformat()
    assert await MS.gap_conflict(m, "bath", 4, (d0 + timedelta(days=7)).isoformat()) is None
    assert await MS.gap_conflict(m, "bath", 4, (d0 - timedelta(days=7)).isoformat()) is None
    assert await MS.gap_conflict(m, "bath", 1, (d0 + timedelta(days=1)).isoformat()) is None   # monthly plans are limited by the cycle instead


async def test_quote_does_not_cover_a_visit_too_close_to_another(db):
    d0 = T + timedelta(days=3)
    await book(db, d0.isoformat())
    near = S.QuoteIn(service_id="bath", household_id="h1", units=2, date=(d0 + timedelta(days=2)).isoformat(), slot="10:00")
    q = await S.build_quote(USER, near)
    assert q["covered"] is False and "every 7 days" in q["membership_note"] and (d0 + timedelta(days=7)).isoformat() in q["membership_note"]
    ok = S.QuoteIn(service_id="bath", household_id="h1", units=2, date=(d0 + timedelta(days=7)).isoformat(), slot="10:00")
    assert (await S.build_quote(USER, ok))["covered"] is True


async def test_schedule_books_on_the_chosen_weekday_a_week_apart_and_free(db):
    wd = 5
    await db.settings.insert_one({"id": "global", "booking_days_ahead": 21, "slot_times": ["10:00", "14:00"]})
    C.SETTINGS_CACHE = None if hasattr(C, "SETTINGS_CACHE") else None
    s = {"id": "s1", "user_id": "u1", "membership_id": "m1", "service_id": "bath", "weekday": wd, "slot": "14:00", "status": "active"}
    await db.membership_schedules.insert_one(dict(s))
    m = await db.memberships.find_one({"id": "m1"}, {"_id": 0})
    made = await MS.fill(s, await C.membership_view(m))
    rows = sorted([b async for b in db.bookings.find({"membership_id": "m1", "covered": True})], key=lambda b: b["date"])
    assert made == len(rows) and made >= 2
    assert all(C.date.fromisoformat(b["date"]).weekday() == wd and b["slot"] == "14:00" and float(b["total"]) == 0 for b in rows)
    assert all((C.date.fromisoformat(rows[i + 1]["date"]) - C.date.fromisoformat(rows[i]["date"])).days >= 7 for i in range(len(rows) - 1))
    assert await MS.fill(s, await C.membership_view(m)) == 0           # running again never double-books


async def test_cannot_schedule_a_service_outside_the_plan(db):
    await db.settings.insert_one({"id": "global", "slot_times": ["14:00"]})
    with pytest.raises(HTTPException) as e:
        await MS.set_schedule(MS.ScheduleIn(service_id="other", weekday=5, slot="14:00"), USER)
    assert e.value.status_code == 404
