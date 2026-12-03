"""'Cover all your bathrooms': the suggestion reads the home layout and prices through the engine (floor included)."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core
import home_plan as HP
import membership_engine as ME

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = ME.db = HP.db = d
    await d.services.insert_one({"id": "bath", "name": "Bathroom Care", "price": 328, "unit_label": "bathroom", "active": True, "sort": 1})
    await d.households.insert_one({"id": "h1", "user_id": "u1", "bathrooms": 3, "created_at": "2026-01-01"})
    return d


async def test_pack_is_the_base_and_only_extras_are_priced(db):
    await db.plans.insert_one({"id": "hc", "name": "Home Care", "active": True, "price": 999, "gst_rate": 18, "price_includes_gst": False,
                               "items": [{"service_id": "bath", "units": 1, "visits_per_month": 1}]})
    s = (await HP.suggestion("u1"))["suggestions"][0]
    assert s["pack"]["name"] == "Home Care" and s["gap"] == 2
    o = {x["frequency"]: x for x in s["options"]}["monthly"]
    assert o["monthly_ex_gst"] == pytest.approx(328 * 2 * 0.9, abs=0.1)
    assert o["with_pack_ex_gst"] == pytest.approx(999 + o["monthly_ex_gst"], abs=0.1)
    assert o["with_pack_total"] == pytest.approx(o["with_pack_ex_gst"] * 1.18, abs=0.1)


async def test_three_bathrooms_priced_per_frequency(db):
    out = await HP.suggestion("u1")
    assert out["default_frequency"] == "fortnightly"
    s = out["suggestions"][0]
    assert s["home_units"] == 3 and s["gap"] == 3
    by = {o["frequency"]: o for o in s["options"]}
    assert by["monthly"]["monthly_ex_gst"] == pytest.approx(328 * 3 * 0.9, abs=0.1)
    assert by["fortnightly"]["monthly_ex_gst"] == pytest.approx(by["monthly"]["monthly_ex_gst"] * 2, abs=0.1)
    assert all(o["per_unit_visit_ex_gst"] >= 285 - 0.01 for o in s["options"])


async def test_no_household_gives_no_suggestion(db):
    assert (await HP.suggestion("nobody"))["suggestions"] == []


async def test_membership_covering_one_leaves_gap_of_two(db):
    await db.memberships.insert_one({"id": "m1", "user_id": "u1", "status": "active", "start_date": "2026-01-01", "end_date": "2099-01-01",
                                     "entitlements": [{"service_id": "bath", "units_per_visit": 1, "visits_per_month": 1, "visits_total": 1}]})
    out = await HP.suggestion("u1")
    assert out["has_membership"] and out["suggestions"][0]["gap"] == 2
