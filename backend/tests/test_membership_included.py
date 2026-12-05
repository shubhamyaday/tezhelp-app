"""'What's included': per-service units, frequency and this month's utilisation."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "mi_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import timedelta

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core as C
import membership_included as MI

pytestmark = pytest.mark.asyncio
U = {"id": "u1"}


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["mi_test"]
    C.db = MI.db = d
    t = C.today_ist()
    await d.services.insert_many([{"id": "bath", "name": "Bathroom Care", "unit_label": "per bathroom"}, {"id": "kit", "name": "Kitchen Care", "unit_label": "per kitchen"}])
    await d.memberships.insert_one({"id": "m1", "user_id": "u1", "status": "active", "household_id": "h", "start_date": (t - timedelta(days=40)).isoformat(), "end_date": (t + timedelta(days=20)).isoformat(),
                                    "plan_snapshot": {"name": "Premium"}, "visits_total": 4,
                                    "entitlements": [{"service_id": "bath", "name": "Bathroom Care", "unit_label": "per bathroom", "units_per_visit": 1, "visits_per_month": 1, "visits_total": 2},
                                                     {"service_id": "kit", "name": "Kitchen Care", "unit_label": "per kitchen", "units_per_visit": 1, "visits_per_month": 1, "visits_total": 2}]})
    await d.households.insert_one({"id": "h", "name": "Home", "bathrooms": 2, "kitchens": 1})
    return d


async def test_chips_frequency_and_this_months_usage(db):
    t = C.today_ist()
    await db.bookings.insert_many([
        {"id": "b1", "membership_id": "m1", "covered": True, "service_id": "bath", "date": t.isoformat(), "slot": "10:00", "status": "completed", "code": "A"},
        {"id": "b0", "membership_id": "m1", "covered": True, "service_id": "kit", "date": (t - timedelta(days=35)).isoformat(), "slot": "10:00", "status": "completed", "code": "OLD"},   # last cycle
        {"id": "b2", "membership_id": "m1", "covered": True, "service_id": "kit", "date": (t + timedelta(days=3)).isoformat(), "slot": "10:00", "status": "confirmed", "code": "B"}])
    r = (await MI.build(U))["membership"]
    assert r["chips"] == ["1 Bathroom", "1 Kitchen"]
    by = {i["service_id"]: i for i in r["items"]}
    assert by["bath"]["state"] == "used" and by["bath"]["frequency"] == "Once a month"
    assert by["kit"]["state"] == "scheduled" and by["kit"]["done"] == 0 and by["kit"]["booked"] == 1     # last cycle's visit does not count
    assert r["all_done"] is False and r["home"]["bathrooms"] == 2


async def test_cancelled_visits_do_not_count_and_non_member_gets_none(db):
    t = C.today_ist()
    await db.bookings.insert_one({"id": "b1", "membership_id": "m1", "covered": True, "service_id": "bath", "date": t.isoformat(), "slot": "10:00", "status": "cancelled", "code": "A"})
    r = (await MI.build(U))["membership"]
    assert {i["service_id"]: i["state"] for i in r["items"]}["bath"] == "none"
    assert (await MI.build({"id": "nobody"}))["membership"] is None


def test_frequency_and_unit_wording():
    assert MI.freq_label(1) == "Once a month" and MI.freq_label(2) == "Twice a month" and MI.freq_label(4) == "Every week" and MI.freq_label(0.5) == "Once every 2 months"
    assert MI.unit_text(2, "per bathroom") == "2 Bathrooms" and MI.unit_text(1, "per kitchen") == "1 Kitchen"


async def test_visits_left_to_book_drive_the_book_button(db):
    r = await MI.build(U)
    items = r["membership"]["items"]
    assert all(i["can_book"] == (i["remaining"] > 0) for i in items)
    assert r["membership"]["visits_to_book"] == sum(i["remaining"] for i in items if i["can_book"]) and r["membership"]["visits_to_book"] > 0
