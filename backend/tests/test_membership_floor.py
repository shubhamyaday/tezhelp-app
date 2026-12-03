"""Custom membership pricing never takes a unit below the configured floor."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core
import membership_engine as ME

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = ME.db = d
    await d.services.insert_one({"id": "bath", "name": "Bathroom Care", "price": 328, "unit_label": "bathroom", "active": True, "sort": 1})
    return d


def cfg(units, freq, months):
    return ME.MQuoteIn(config=ME.ConfigIn(items=[ME.ItemIn(service_id="bath", units=units, frequency=freq)], commitment_months=months))


async def test_three_bathrooms_fortnightly_respects_floor(db):
    q = await ME.quote_membership(None, cfg(3, "fortnightly", 6).config)
    visits = 3 * 2  # monthly billing: one month per period
    assert q["subtotal"] / visits >= 285 - 0.01


async def test_floor_binds_when_discounts_stack(db):
    q = await ME.quote_membership(None, cfg(1, "monthly", 6).config)
    assert q["subtotal"] == pytest.approx(285, abs=0.1)


async def test_normal_discount_untouched_when_above_floor(db):
    q = await ME.quote_membership(None, cfg(3, "monthly", 1).config)
    assert q["subtotal"] == pytest.approx(328 * 3 * 0.9, abs=0.1)


async def test_floor_can_be_disabled(db):
    await db.settings.update_one({"id": "global"}, {"$set": {"custom_membership": {"min_unit_price": 0}}}, upsert=True)
    q = await ME.quote_membership(None, cfg(1, "monthly", 6).config)
    assert q["subtotal"] < 285
