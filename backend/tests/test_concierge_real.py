"""Chat concierge against the REAL booking code (no fake bridge): coverage, partial coverage, payment-required, ownership."""
from __future__ import annotations

import os
from datetime import timedelta

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "ccr_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core as C
import home_plan as HP
from te.audit import AuditLog
from te.booking import ChatActions
from te.common import DomainError
from te.homes import HomeContextService
from te.principal import Principal
from te.runtime import _real_bridge

pytestmark = pytest.mark.asyncio
U1 = Principal("u-1")


def day(n):
    return (C.today_ist() + timedelta(days=n)).isoformat()


@pytest_asyncio.fixture
async def env(monkeypatch):
    import server
    import push
    db = AsyncMongoMockClient()["ccr_test"]
    C.db = db
    server.db = db
    HP.db = db
    ts = C.now_iso()
    await db.users.insert_one({"id": "u-1", "name": "Asha", "mobile": "+911111111111", "role": "customer", "status": "active", "session_version": 0, "created_at": ts})
    await db.households.insert_one({"id": "hh", "user_id": "u-1", "name": "Home", "flat": "1", "society": "S", "locality": "L", "city": "Gurugram", "pincode": "122001", "bathrooms": 3, "created_at": ts})
    await db.services.insert_one({"id": "svc", "name": "Bathroom Care", "category": "Bathroom", "price": 500, "gst_rate": 18, "duration_mins": 60, "active": True,
                                  "min_units": 1, "max_units": 6, "unit_label": "bathroom"})
    await db.settings.insert_one({"id": "global", "platform_fee": 0})
    today = C.today_ist()
    await db.memberships.insert_one({"id": "m1", "user_id": "u-1", "household_id": "hh", "plan_id": None, "status": "active", "start_date": today.isoformat(),
                                     "end_date": (today + timedelta(days=29)).isoformat(), "visits_total": 1, "visits_used_offset": 0,
                                     "plan_snapshot": {"name": "Premium", "duration_days": 30, "included_service_ids": ["svc"], "household_bound": True},
                                     "entitlements": [{"service_id": "svc", "name": "Bathroom Care", "unit_label": "bathroom", "units_per_visit": 2, "visits_per_month": 1, "visits_total": 1}]})
    free = {day(2): ["10:00", "12:00"]}

    async def avail(service, days=None, member=False):
        return [{"date": d, "slots": [{"time": t, "remaining": 1} for t in ts_]} for d, ts_ in free.items()]
    monkeypatch.setattr(C, "availability", avail)
    monkeypatch.setattr(server, "availability", avail, raising=False)

    async def no_push(*a, **k):
        return None
    monkeypatch.setattr(push, "send_push", no_push)
    e = type("E", (), {})()
    e.db = db
    e.homes = HomeContextService(db)
    e.actions = ChatActions(db, _real_bridge(C), AuditLog(db))
    return e


def propose(e, units):
    return e.actions.propose_booking(U1, home_id=None, homes=e.homes, service_id="svc", units=units, date=day(2), slot="10:00")


async def test_fully_covered_visit_is_booked_on_approval_and_uses_a_visit(env):
    r = await propose(env, 2)
    assert r["proposal"]["summary"]["covered"] is True and r["proposal"]["amount_inr"] == 0
    assert await env.db.bookings.count_documents({}) == 0          # proposing booked nothing
    res = await env.actions.approve(U1, r["proposal"]["proposal_id"])
    b = await env.db.bookings.find_one({"id": res["booking"]["id"]})
    assert res["payment"] is None and b["status"] == "confirmed" and b["covered"] is True and b["membership_id"] == "m1" and b["total"] == 0
    mv = await C.membership_view(await C.active_membership("u-1"))
    assert mv["visits_remaining"] == 0


async def test_third_bathroom_beyond_plan_needs_the_customers_payment(env):
    r = await propose(env, 3)
    s = r["proposal"]
    assert s["summary"]["covered"] is True and s["amount_inr"] > 0 and s["amount_inr"] < 500 * 3 * 1.18   # only the extra unit is charged
    assert await env.db.bookings.count_documents({}) == 0
    with pytest.raises(DomainError):                               # no payment gateway configured in tests: nothing may be created
        await env.actions.approve(U1, s["proposal_id"])
    assert await env.db.bookings.count_documents({"status": "confirmed"}) == 0
    assert (await env.actions.get(U1, s["proposal_id"]))["status"] in ("pending", "expired")


async def test_wrong_home_and_unknown_service_rejected(env):
    with pytest.raises(DomainError):
        await env.actions.propose_booking(U1, home_id="not-mine", homes=env.homes, service_id="svc", units=1, date=day(2), slot="10:00")
    with pytest.raises(DomainError):
        await env.actions.propose_booking(U1, home_id=None, homes=env.homes, service_id="nope", units=1, date=day(2), slot="10:00")
    assert await env.db.te_proposals.count_documents({}) == 0


async def test_slot_that_is_not_open_is_rejected(env):
    with pytest.raises(DomainError) as e:
        await env.actions.propose_booking(U1, home_id=None, homes=env.homes, service_id="svc", units=2, date=day(2), slot="23:00")
    assert e.value.code == "slot_unavailable"


async def test_plan_change_via_real_code_saves_for_renewal_without_charging(env):
    r = await env.actions.propose_plan_change(U1, items=[{"service_id": "svc", "units": 3, "frequency": "monthly"}], when="renewal")
    assert r["proposal"]["summary"]["monthly_total_inr"] > 0 and r["proposal"]["amount_inr"] == 0
    res = await env.actions.approve(U1, r["proposal"]["proposal_id"])
    assert res["saved"] is True and await env.db.orders.count_documents({}) == 0
    assert (await env.db.memberships.find_one({"id": "m1"}))["home_addons"]["items"][0]["units"] == 3
