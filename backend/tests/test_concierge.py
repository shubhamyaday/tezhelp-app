"""Chat concierge (propose -> customer approves) and home-plan customisation."""
from __future__ import annotations

import os
from datetime import timedelta

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "cc_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core as C
import home_plan as HP
from te.audit import AuditLog
from te.booking import BookingBridge, ChatActions
from te.common import DomainError, now
from te.principal import Principal

pytestmark = pytest.mark.asyncio

U1, U2 = Principal("u-1"), Principal("u-2")


class FakeHomes:
    async def require_home(self, principal, home_id):
        if home_id not in (None, "hh"):
            raise DomainError("not_found", "no such home")
        return {"id": "hh", "name": "Sharma Residence"}


class Env:
    pass


@pytest_asyncio.fixture
async def env():
    e = Env()
    e.db = AsyncMongoMockClient()["cc_test"]
    C.db = e.db
    HP.db = e.db
    e.total, e.covered, e.slot_ok, e.created, e.released = 0.0, True, True, [], []

    async def quote(uid, body):
        return {"total": e.total, "covered": e.covered, "note": "Covered by your membership." if e.covered else "",
                "service": {"name": "Bathroom Care", "unit_label": "bathroom"}, "lines": [{"name": "Bathroom Care", "amount": e.total}]}

    async def create(uid, body):
        e.created.append((uid, body))
        paid = e.total > 0
        b = {"id": f"b{len(e.created)}", "code": "TZ1", "status": "pending_payment" if paid else "confirmed", "date": body["date"], "slot": body["slot"], "total": e.total}
        return {"booking": b, "payment": {"order_id": "order_x", "amount": int(e.total * 100)} if paid else None}

    async def slot_free(sid, d, slot):
        return e.slot_ok

    async def overview(uid):
        return {"membership": None}

    async def plan_quote(uid, items, when):
        return {"monthly_total": 531.0, "due_today": 0.0, "note": "n", "lines": [{"name": "Bathroom Care", "target_units": 3, "unit_label": "bathroom",
                                                                               "frequency_label": "Once a month", "monthly_extra_ex_gst": 450.0}]}

    async def plan_apply(uid, items, when, idem):
        return {"saved": True}

    async def release(uid, bid):
        if e.released == ["fail"]:
            return False
        e.released.append((uid, bid))
        return True

    e.actions = ChatActions(e.db, BookingBridge(quote, create, slot_free, overview, plan_quote, plan_apply, release), AuditLog(e.db))
    return e


def propose(e, p=U1, **kw):
    return e.actions.propose_booking(p, home_id=None, homes=FakeHomes(), service_id="svc-bath", units=3, date="2026-12-05", slot="10:00", **kw)


# ------------------------------------------------------------------ approval flow
async def test_propose_books_nothing(env):
    r = await propose(env)
    assert r["proposal"]["status"] == "pending" and r["proposal"]["summary"]["covered"] is True
    assert env.created == []


async def test_only_approval_books_and_only_once(env):
    pid = (await propose(env))["proposal"]["proposal_id"]
    res = await env.actions.approve(U1, pid)
    assert res["proposal"]["status"] == "approved" and res["booking"]["status"] == "confirmed" and res["payment"] is None
    assert len(env.created) == 1 and env.created[0][1]["idempotency_key"] == f"tez-{pid}"
    with pytest.raises(DomainError) as e:
        await env.actions.approve(U1, pid)
    assert e.value.code == "not_pending" and len(env.created) == 1


async def test_not_covered_waits_for_customer_payment(env):
    env.covered, env.total = False, 1180.0
    pid = (await propose(env))["proposal"]["proposal_id"]
    res = await env.actions.approve(U1, pid)
    assert res["proposal"]["status"] == "awaiting_payment" and res["booking"]["status"] == "pending_payment" and res["payment"]["order_id"] == "order_x"


async def test_cancel_unpaid_releases_the_held_slot(env):
    env.covered, env.total = False, 1180.0
    pid = (await propose(env))["proposal"]["proposal_id"]
    await env.actions.approve(U1, pid)
    out = await env.actions.cancel(U1, pid)
    assert out["status"] == "cancelled" and env.released == [("u-1", "b1")]
    with pytest.raises(DomainError):
        await env.actions.cancel(U1, pid)


async def test_cancel_before_approval_just_withdraws(env):
    pid = (await propose(env))["proposal"]["proposal_id"]
    assert (await env.actions.cancel(U1, pid))["status"] == "cancelled" and env.released == [] and env.created == []


async def test_cancel_is_owner_only_and_never_touches_paid_bookings(env):
    env.covered, env.total = False, 1180.0
    pid = (await propose(env))["proposal"]["proposal_id"]
    await env.actions.approve(U1, pid)
    with pytest.raises(DomainError):
        await env.actions.cancel(U2, pid)
    env.released = ["fail"]            # the booking is no longer an unpaid hold
    with pytest.raises(DomainError) as e:
        await env.actions.cancel(U1, pid)
    assert e.value.code == "cannot_release" and (await env.actions.get(U1, pid))["status"] == "awaiting_payment"


async def test_price_change_blocks_approval(env):
    env.total, env.covered = 500.0, False
    pid = (await propose(env))["proposal"]["proposal_id"]
    env.total = 650.0
    with pytest.raises(DomainError) as e:
        await env.actions.approve(U1, pid)
    assert e.value.code == "price_changed" and env.created == []
    assert (await env.actions.get(U1, pid))["status"] == "expired"


async def test_coverage_change_blocks_approval(env):
    pid = (await propose(env))["proposal"]["proposal_id"]
    env.covered = False
    with pytest.raises(DomainError) as e:
        await env.actions.approve(U1, pid)
    assert e.value.code == "price_changed" and env.created == []


async def test_slot_taken_blocks_approval(env):
    pid = (await propose(env))["proposal"]["proposal_id"]
    env.slot_ok = False
    with pytest.raises(DomainError) as e:
        await env.actions.approve(U1, pid)
    assert e.value.code == "slot_unavailable" and env.created == []


async def test_expired_proposal_cannot_be_approved(env):
    pid = (await propose(env))["proposal"]["proposal_id"]
    await env.db.te_proposals.update_one({"id": pid}, {"$set": {"expires_at": now() - timedelta(minutes=1)}})
    with pytest.raises(DomainError) as e:
        await env.actions.approve(U1, pid)
    assert e.value.code == "not_pending" and env.created == []


async def test_other_customer_cannot_see_or_approve(env):
    pid = (await propose(env))["proposal"]["proposal_id"]
    for call in (env.actions.approve, env.actions.get, env.actions.decline):
        with pytest.raises(DomainError) as e:
            await call(U2, pid)
        assert e.value.code == "not_found"
    assert env.created == [] and await env.actions.open_for(U2) == []


async def test_decline_then_approve_fails(env):
    pid = (await propose(env))["proposal"]["proposal_id"]
    assert (await env.actions.decline(U1, pid))["status"] == "declined"
    with pytest.raises(DomainError):
        await env.actions.approve(U1, pid)
    assert env.created == []


async def test_unknown_home_is_rejected(env):
    with pytest.raises(DomainError) as e:
        await env.actions.propose_booking(U1, home_id="someone-elses", homes=FakeHomes(), service_id="svc-bath", units=1, date="2026-12-05", slot="10:00")
    assert e.value.code == "not_found"


# ------------------------------------------------------------------ admin limits
async def test_amount_limit(env):
    env.covered, env.total = False, 6000.0
    with pytest.raises(DomainError) as e:
        await propose(env)
    assert e.value.code == "over_limit"
    assert await env.db.te_proposals.count_documents({}) == 0


async def test_daily_proposal_limit(env):
    await env.db.settings.insert_one({"id": "global", "te_actions": {"max_proposals_per_day": 2}})
    await propose(env)
    await propose(env)
    with pytest.raises(DomainError) as e:
        await propose(env)
    assert e.value.code == "daily_limit"


async def test_daily_paid_limit(env):
    await env.db.settings.insert_one({"id": "global", "te_actions": {"max_paid_per_day": 1500}})
    env.covered, env.total = False, 1000.0
    pid = (await propose(env))["proposal"]["proposal_id"]
    await env.actions.approve(U1, pid)
    with pytest.raises(DomainError) as e:
        await propose(env)
    assert e.value.code == "daily_limit"


async def test_actions_can_be_switched_off(env):
    await env.db.settings.insert_one({"id": "global", "te_actions": {"enabled": False}})
    with pytest.raises(DomainError) as e:
        await propose(env)
    assert e.value.code == "actions_disabled"


async def test_plan_change_renewal_is_free_until_approved(env):
    r = await env.actions.propose_plan_change(U1, items=[{"service_id": "svc-bath", "units": 3, "frequency": "monthly"}], when="renewal")
    pid = r["proposal"]["proposal_id"]
    assert r["proposal"]["summary"]["due_today_inr"] == 0.0
    res = await env.actions.approve(U1, pid)
    assert res["proposal"]["status"] == "approved" and res["saved"] is True


# ------------------------------------------------------------------ home plan: units vs coverage, pricing
async def seed_home(db, *, bathrooms=3):
    today = C.today_ist()
    await db.settings.insert_one({"id": "global", "custom_membership": {"member_discount_pct": 10, "frequencies": [
        {"key": "monthly", "label": "Once a month", "visits_per_month": 1, "discount_pct": 0},
        {"key": "weekly", "label": "Every week", "visits_per_month": 4, "discount_pct": 10}]}})
    await db.users.insert_one({"id": "u-1", "name": "A", "mobile": "+911", "role": "customer", "status": "active"})
    await db.households.insert_one({"id": "hh", "user_id": "u-1", "name": "Home", "bathrooms": 1})
    for i in range(bathrooms):
        await db.home_bathrooms.insert_one({"id": f"b{i}", "household_id": "hh"})
    await db.home_kitchens.insert_one({"id": "k1", "household_id": "hh"})
    await db.services.insert_many([
        {"id": "svc-bath", "name": "Bathroom Care", "price": 500, "gst_rate": 18, "unit_label": "bathroom", "active": True, "max_units": 6},
        {"id": "svc-kit", "name": "Kitchen Care", "price": 700, "gst_rate": 18, "unit_label": "kitchen", "active": True, "max_units": 2, "member_price": 600}])
    m = {"id": "m1", "user_id": "u-1", "household_id": "hh", "status": "active", "start_date": today.isoformat(),
         "end_date": (today + timedelta(days=29)).isoformat(), "visits_total": 2, "plan_snapshot": {"name": "Premium", "duration_days": 30},
         "entitlements": [{"service_id": "svc-bath", "name": "Bathroom Care", "unit_label": "bathroom", "units_per_visit": 2, "visits_per_month": 1, "visits_total": 1},
                          {"service_id": "svc-kit", "name": "Kitchen Care", "unit_label": "kitchen", "units_per_visit": 1, "visits_per_month": 1, "visits_total": 1}]}
    await db.memberships.insert_one(m)
    return m


async def test_overview_flags_the_third_bathroom(env):
    await seed_home(env.db)
    o = await HP.overview("u-1")
    bath = next(r for r in o["coverage"] if r["service_id"] == "svc-bath")
    kit = next(r for r in o["coverage"] if r["service_id"] == "svc-kit")
    assert o["home_units"]["bathrooms"] == 3 and bath["gap"] == 1 and kit["gap"] == 0


async def test_price_of_third_bathroom_and_weekly(env):
    m = await seed_home(env.db)
    q1 = await HP.quote_adjustment(m, [HP.AdjItem(service_id="svc-bath", units=3, frequency="monthly")])
    assert q1["monthly_ex_gst"] == 450.0 and q1["monthly_total"] == 531.0 and q1["due_today"] == 0.0
    q2 = await HP.quote_adjustment(m, [HP.AdjItem(service_id="svc-bath", units=3, frequency="weekly")])
    assert q2["lines"][0]["rate_per_unit_visit"] == 405.0 and q2["monthly_ex_gst"] == 4050.0 and q2["monthly_total"] == 4779.0
    assert q2["lines"][0]["extra_visits_per_month"] == 3


async def test_already_covered_costs_nothing_and_member_price_is_used(env):
    m = await seed_home(env.db)
    q = await HP.quote_adjustment(m, [HP.AdjItem(service_id="svc-bath", units=2, frequency="monthly"), HP.AdjItem(service_id="svc-kit", units=1, frequency="monthly")])
    assert q["monthly_total"] == 0 and all(l["already_covered"] for l in q["lines"])
    q = await HP.quote_adjustment(m, [HP.AdjItem(service_id="svc-kit", units=2, frequency="monthly")])
    assert q["monthly_ex_gst"] == 600.0       # admin member_price, not 700 less discount


async def test_bad_inputs_rejected(env):
    from fastapi import HTTPException
    m = await seed_home(env.db)
    for items in ([HP.AdjItem(service_id="nope", units=1)], [HP.AdjItem(service_id="svc-bath", units=2, frequency="daily")],
                  [HP.AdjItem(service_id="svc-bath", units=9)], [HP.AdjItem(service_id="svc-bath", units=2), HP.AdjItem(service_id="svc-bath", units=3)]):
        with pytest.raises(HTTPException):
            await HP.quote_adjustment(m, items)


async def test_saving_for_renewal_charges_nothing_and_is_editable(env):
    await seed_home(env.db)
    user = await env.db.users.find_one({"id": "u-1"}, {"_id": 0})
    r = await HP.save_adjustment(user, HP.AdjustIn(items=[HP.AdjItem(service_id="svc-bath", units=3, frequency="weekly")], when="renewal"))
    assert r["saved"] and await env.db.orders.count_documents({}) == 0
    r = await HP.save_adjustment(user, HP.AdjustIn(items=[HP.AdjItem(service_id="svc-bath", units=3, frequency="monthly")], when="renewal"))
    assert (await env.db.memberships.find_one({"id": "m1"}))["home_addons"]["items"][0]["frequency"] == "monthly"
    await HP.save_adjustment(user, HP.AdjustIn(items=[], when="renewal"))
    assert "home_addons" not in await env.db.memberships.find_one({"id": "m1"})


async def test_paid_addon_adds_visits_once(env):
    m = await seed_home(env.db)
    q = await HP.quote_adjustment(m, [HP.AdjItem(service_id="svc-bath", units=3, frequency="weekly")], "now")
    order = {"id": "o1", "user_id": "u-1", "kind": "membership_addon", "intent": {"membership_id": "m1", "quote": q, "effective": "now",
             "items": [{"service_id": "svc-bath", "units": 3, "frequency": "weekly"}]}}
    await HP.apply_addon_order(order)
    await HP.apply_addon_order(order)       # replayed webhook / double verify
    got = await env.db.memberships.find_one({"id": "m1"})
    bath = next(e for e in got["entitlements"] if e["service_id"] == "svc-bath")
    assert bath["units_per_visit"] == 3 and bath["visits_per_month"] == 4
    assert bath["visits_total"] == 1 + max(1, round(3 * min(1.0, q["remaining_days"] / 30)))
    assert got["addon_order_ids"] == ["o1"]


async def test_no_membership_no_customisation(env):
    from fastapi import HTTPException
    await env.db.users.insert_one({"id": "u-9", "name": "B", "mobile": "+919", "role": "customer"})
    with pytest.raises(HTTPException):
        await HP.save_adjustment({"id": "u-9"}, HP.AdjustIn(items=[HP.AdjItem(service_id="x", units=1)], when="renewal"))


async def test_double_tap_creates_one_booking(env):
    import asyncio
    pid = (await propose(env))["proposal"]["proposal_id"]
    res = await asyncio.gather(env.actions.approve(U1, pid), env.actions.approve(U1, pid), return_exceptions=True)
    assert sum(1 for r in res if isinstance(r, dict)) == 1 and len(env.created) == 1


async def test_real_release_treats_expired_or_cancelled_holds_as_released(env):
    from types import SimpleNamespace
    from te.runtime import _real_bridge
    await env.db.bookings.insert_many([{"id": "bx", "user_id": "u-1", "status": "expired"}, {"id": "bc", "user_id": "u-1", "status": "cancelled"},
                                       {"id": "bp", "user_id": "u-1", "status": "confirmed"}])
    br = _real_bridge(SimpleNamespace(db=env.db))
    assert await br.release("u-1", "bx") and await br.release("u-1", "bc")
    assert not await br.release("u-1", "bp") and not await br.release("u-2", "bx") and not await br.release("u-1", "nope")
