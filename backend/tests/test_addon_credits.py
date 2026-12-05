"""Free add-on credits per plan cycle, and the per-plan Tez daily cap."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from starlette.requests import Request

import core
core.FREE_ADDON_CREDITS = True   # these tests cover the credit mechanism itself
import server as S
import tez as T

pytestmark = pytest.mark.asyncio
USER = {"id": "u1", "name": "Asha K", "mobile": "9000000001"}


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = S.db = T.db = d
    T.rate_limit = lambda *a, **k: None
    today = core.today_ist().isoformat()
    await d.services.insert_one({"id": "bath", "name": "Bathroom Care", "price": 328, "member_price": 299, "gst_rate": 18, "unit_label": "bathroom",
                                 "active": True, "one_time_enabled": True, "min_units": 1, "max_units": 5, "duration_mins": 60})
    await d.addons.insert_many([{"id": "a1", "name": "Mirror polish", "price": 99, "gst_rate": 18, "active": True, "service_ids": ["bath"], "max_qty": 2},
                                {"id": "a2", "name": "Tap shine", "price": 49, "gst_rate": 18, "active": True, "service_ids": ["bath"], "max_qty": 2}])
    await d.households.insert_one({"id": "h1", "user_id": "u1", "name": "Home"})
    await d.plans.insert_one({"id": "p99", "name": "Member", "active": True, "free_addons_per_month": 1, "tez_daily_limit": 2})
    await d.memberships.insert_one({"id": "m1", "user_id": "u1", "plan_id": "p99", "status": "active", "start_date": today, "end_date": "2099-01-01",
                                    "plan_snapshot": {"name": "Member"}, "entitlements": [], "visits_total": 0, "household_id": "h1"})
    return d


def qin(*addons):
    return S.QuoteIn(service_id="bath", household_id="h1", units=1, date=core.today_ist().isoformat(), slot="10:00",
                     addons=[S.AddonSel(id=i, qty=q) for i, q in addons])


async def test_most_valuable_addon_is_free_first(db):
    q = await S.build_quote(USER, qin(("a1", 1), ("a2", 1)))
    assert q["free_addons"] == 1
    free = [l for l in q["lines"] if l["kind"] == "addon" and l["covered"]]
    assert [l["ref_id"] for l in free] == ["a1"]
    assert q["addon_credits"]["remaining_after"] == 0


async def test_only_one_credit_even_if_two_units(db):
    q = await S.build_quote(USER, qin(("a1", 2)))
    paid = [l for l in q["lines"] if l["kind"] == "addon" and not l["covered"]]
    assert q["free_addons"] == 1 and paid[0]["qty"] == 1


async def test_credit_used_by_live_booking_is_gone(db):
    await db.bookings.insert_one({"id": "b1", "credit_membership_id": "m1", "free_addons": 1, "status": "confirmed",
                                  "credit_cycle_start": (await core.addon_credits(await db.memberships.find_one({"id": "m1"})))["cycle_start"]})
    q = await S.build_quote(USER, qin(("a1", 1)))
    assert q["free_addons"] == 0


async def test_cancelled_booking_returns_the_credit(db):
    cs = (await core.addon_credits(await db.memberships.find_one({"id": "m1"})))["cycle_start"]
    await db.bookings.insert_one({"id": "b1", "credit_membership_id": "m1", "free_addons": 1, "status": "cancelled", "credit_cycle_start": cs})
    assert (await S.build_quote(USER, qin(("a1", 1))))["free_addons"] == 1


async def test_non_member_gets_no_credit(db):
    await db.memberships.delete_many({})
    assert (await S.build_quote(USER, qin(("a1", 1))))["free_addons"] == 0


async def test_tez_daily_cap(db):
    req = Request({"type": "http", "client": ("9.9.9.9", 1), "headers": [], "method": "GET", "path": "/", "query_string": b""})
    for _ in range(2):
        await T.tez_message(T.TezAskIn(text="hello"), req, USER)
    with pytest.raises(HTTPException) as e:
        await T.tez_message(T.TezAskIn(text="hello again"), req, USER)
    assert e.value.status_code == 429


async def test_member_gets_the_member_discount_when_the_service_has_no_member_price(db):
    await db.services.update_one({"id": "bath"}, {"$unset": {"member_price": ""}, "$set": {"price": 129}})     # like Home Reset: list price only
    q = await S.build_quote(USER, qin())
    svc = [l for l in q["lines"] if l["kind"] == "service"][0]
    assert svc["unit_price"] == 116.1                                   # 129 less the default 10% member discount
    d = q["breakup"]["discounts"]
    assert [x["key"] for x in d] == ["member_price"] and d[0]["label"] == "Member price (10% off)"
    assert q["breakup"]["total"] == q["total"]


async def test_an_admin_member_price_still_wins_and_regular_customers_pay_list(db):
    q = await S.build_quote(USER, qin())
    assert [l for l in q["lines"] if l["kind"] == "service"][0]["unit_price"] == 299
    await db.memberships.delete_many({})
    q2 = await S.build_quote(USER, qin())
    assert [l for l in q2["lines"] if l["kind"] == "service"][0]["unit_price"] == 328 and q2["member_savings"] > 0


async def test_catalog_shows_the_same_member_price_that_bookings_charge(db):
    import extras
    extras.db = db
    await db.services.update_one({"id": "bath"}, {"$unset": {"member_price": ""}, "$set": {"price": 200}})
    cat = (await S.catalog_services())[0]
    assert cat["member_price"] == 180.0 == (await S.member_unit_price(await db.services.find_one({"id": "bath"})))
    assert (await S.catalog_service("bath", None))["member_price"] == 180.0


async def test_launch_policy_members_pay_for_every_addon():
    core.FREE_ADDON_CREDITS = False
    try:
        r = await core.addon_credits({"id": "m", "status": "active", "plan_id": "p99", "start_date": "2026-01-01"})
        assert r["per_month"] == 0 and r["remaining"] == 0
    finally:
        core.FREE_ADDON_CREDITS = True
