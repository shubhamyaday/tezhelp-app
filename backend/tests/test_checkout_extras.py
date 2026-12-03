"""One checkout for a pack plus the extras that fit it to the home; extras stay on the same autopay and renewal."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import core
import home_plan as HP
import membership_engine as ME
import server as S

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = ME.db = HP.db = S.db = d
    await d.services.insert_one({"id": "bath", "name": "Bathroom Care", "price": 328, "member_price": 299, "gst_rate": 18, "unit_label": "bathroom",
                                 "active": True, "max_units": 6, "sort": 1})
    await d.plans.insert_one({"id": "hc", "name": "Home Care", "active": True, "price": 999, "gst_rate": 18, "price_includes_gst": False, "duration_days": 30,
                              "commitment_months": 1, "billing": "monthly", "visits_per_cycle": 1, "customizable": False,
                              "items": [{"service_id": "bath", "units": 1, "visits_per_month": 1}]})
    return d


def x(units, freq):
    return [ME.ItemIn(service_id="bath", units=units, frequency=freq)]


async def test_plain_pack_is_unchanged(db):
    q = await ME.quote_membership("hc", None)
    assert q["subtotal"] == 999 and q["extras"] == []


async def test_two_extra_bathrooms_monthly(db):
    q = await ME.quote_membership("hc", None, x(3, "monthly"))
    assert q["subtotal"] == pytest.approx(999 + 2 * 299, abs=0.1)
    assert q["due_today"] == pytest.approx(q["subtotal"] * 1.18, abs=0.1)
    e = q["entitlements"][0]
    assert e["units_per_visit"] == 3 and e["visits_total"] == 1
    assert q["extras"] == [{"service_id": "bath", "units": 3, "frequency": "monthly"}]


async def test_fortnightly_charges_every_unit_visit_the_pack_does_not_cover(db):
    q = await ME.quote_membership("hc", None, x(3, "fortnightly"))
    assert q["subtotal"] == pytest.approx(999 + 5 * 299, abs=0.1)    # 3 units x 2 visits = 6, the pack covers 1
    assert q["entitlements"][0]["visits_total"] == 2


async def test_extras_that_the_pack_already_covers_cost_nothing(db):
    q = await ME.quote_membership("hc", None, x(1, "monthly"))
    assert q["subtotal"] == 999 and q["extras"] == []


async def test_floor_applies_to_extras(db):
    await db.services.update_one({"id": "bath"}, {"$set": {"member_price": 200}})
    q = await ME.quote_membership("hc", None, x(2, "monthly"))
    assert q["subtotal"] == pytest.approx(999 + 285, abs=0.1)


async def test_too_many_units_rejected(db):
    with pytest.raises(HTTPException):
        await ME.quote_membership("hc", None, x(9, "monthly"))


async def test_activation_keeps_extras_and_amount_for_autopay_and_renewal(db):
    q = await ME.quote_membership("hc", None, x(3, "monthly"))
    m = await ME.activate_membership("u1", {"quote": q, "plan_id": "hc", "household_id": None, "renewal": False}, "pay1", "app")
    assert m["extras"] == q["extras"] and m["entitlements"][0]["units_per_visit"] == 3
    assert ME.autopay_wanted(q) and q["due_today"] > 1178.82      # autopay collects pack + extras together


async def test_catalogue_lists_customisable_units(db):
    plans = await S.catalog_plans()
    cu = plans[0]["customizable_units"][0]
    assert cu["kind"] == "bathrooms" and cu["covered_units"] == 1 and cu["max_units"] == 6
    assert {f["key"] for f in plans[0]["extras_frequencies"]} >= {"monthly", "fortnightly", "weekly"}


async def test_card_price_matches_checkout_price(db):
    await db.households.insert_one({"id": "h1", "user_id": "u1", "bathrooms": 3, "created_at": "2026-01-01"})
    s = (await HP.suggestion("u1"))["suggestions"][0]
    for o in s["options"]:
        q = await ME.quote_membership("hc", None, x(3, o["frequency"]))
        assert q["due_today"] == pytest.approx(o["with_pack_total"], abs=0.1)


async def test_home_reset_rooms_can_be_fitted_and_keep_the_member_price(db):
    await db.services.insert_one({"id": "reset", "name": "Home Reset", "price": 129, "member_price": 99, "gst_rate": 18, "unit_label": "room",
                                  "active": True, "max_units": 8, "sort": 3})
    await db.plans.update_one({"id": "hc"}, {"$push": {"items": {"service_id": "reset", "units": 1, "visits_per_month": 1}}})
    cu = {u["service_id"]: u for u in (await S.catalog_plans())[0]["customizable_units"]}
    assert cu["reset"]["kind"] == "rooms" and cu["reset"]["covered_units"] == 1 and cu["reset"]["max_units"] == 8
    q = await ME.quote_membership("hc", None, [ME.ItemIn(service_id="reset", units=3, frequency="monthly")])
    assert q["subtotal"] == pytest.approx(999 + 2 * 99, abs=0.1)         # the ₹285 floor must not lift a ₹99 room back to list price


async def test_service_can_set_its_own_floor(db):
    await db.services.update_one({"id": "bath"}, {"$set": {"min_unit_price": 310}})
    q = await ME.quote_membership("hc", None, x(2, "monthly"))
    assert q["subtotal"] == pytest.approx(999 + 310, abs=0.1)


async def test_extras_show_the_member_saving_and_the_frequency_discount_by_name(db):
    await db.settings.update_one({"id": "global"}, {"$set": {"custom_membership": {"member_discount_pct": 10, "min_unit_price": 0,
        "frequencies": [{"key": "monthly", "label": "Once a month", "visits_per_month": 1, "discount_pct": 0},
                        {"key": "weekly", "label": "Every week", "visits_per_month": 4, "discount_pct": 5}]}}}, upsert=True)
    q = await ME.quote_membership("hc", None, x(2, "weekly"))
    b = q["breakup"]
    assert b["balanced"] and b["taxable"] == q["subtotal"]
    keys = {d["key"]: d for d in b["discounts"]}
    # 2 bathrooms x 4 weekly visits = 8 unit-visits, the pack covers 1: 7 extra at list 328, member 299, weekly 5% off
    assert keys["member_price"]["amount"] == pytest.approx(7 * 29, abs=0.1)
    assert keys["frequency"]["amount"] == pytest.approx(7 * 299 * 0.05, abs=0.2)
    assert q["extras_savings"] == pytest.approx(keys["member_price"]["amount"] + keys["frequency"]["amount"], abs=0.01)
    assert keys["frequency"]["label"] == "Visit-frequency discount (5%)"
