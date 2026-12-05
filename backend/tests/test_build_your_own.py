"""A plan with no default services or visits: the customer picks them, and the price is only the sum of their choices."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "byo_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import core
import membership_engine as ME
import home_plan as HP
import server as S

pytestmark = pytest.mark.asyncio
USER = {"id": "u1", "name": "Asha", "mobile": "9000000001"}


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["byo_test"]
    core.db = ME.db = S.db = HP.db = d
    await d.services.insert_many([
        {"id": "bath", "name": "Bathroom Care", "price": 400, "gst_rate": 18, "unit_label": "bathroom", "active": True, "max_units": 5, "sort": 1},
        {"id": "kit", "name": "Kitchen Care", "price": 500, "gst_rate": 18, "unit_label": "kitchen", "active": True, "max_units": 3, "sort": 2}])
    await d.plans.insert_one({"id": "byo", "name": "Fit to your home", "active": True, "price": 0, "gst_rate": 18, "items": [], "included_service_ids": [],
                              "duration_days": 30, "commitment_months": 1, "billing": "monthly"})
    return d


async def test_catalogue_offers_every_service_to_build_from(db):
    p = (await S.catalog_plans())[0]
    assert p["build_your_own"] is True and p["quote"]["entitlements"] == []
    assert [u["service_id"] for u in p["customizable_units"]] == ["bath", "kit"] and all(u["covered_units"] == 0 for u in p["customizable_units"])


async def test_price_is_only_the_chosen_services_in_one_plan_price(db):
    q = await ME.quote_membership("byo", None, [ME.ItemIn(service_id="bath", units=2, frequency="monthly"), ME.ItemIn(service_id="kit", units=1, frequency="monthly")])
    assert [e["service_id"] for e in q["entitlements"]] == ["bath", "kit"]
    assert q["due_today"] > 0 and all(l["amount"] > 0 for l in q["lines"]) and len(q["lines"]) == 2
    assert q["subtotal"] == pytest.approx(sum(l["amount"] for l in q["lines"]))     # nothing added on top: no fee, no separate line
    assert q["period_price"] > 0


async def test_cannot_buy_it_with_nothing_chosen(db):
    await db.households.insert_one({"id": "h1", "user_id": "u1", "name": "Home"})
    with pytest.raises(HTTPException) as e:
        await ME.purchase_membership(ME.PurchaseIn(plan_id="byo", household_id="h1", idempotency_key="k" * 10), USER)
    assert e.value.status_code == 400
