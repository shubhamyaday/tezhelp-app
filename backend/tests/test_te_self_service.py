"""Tez self-service: a member's own changes via approve-card, with the same app rules, and the things Tez must never do."""
from __future__ import annotations

import os
from datetime import timedelta

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "tss_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient
from pydantic import ValidationError

import core as C
import home_plan as HP
import partner_pay as PP
import partners as PT
from te.audit import AuditLog
from te.booking import ChatActions
from te.common import DomainError
from te.principal import Principal
from te.runtime import _real_bridge
from te.tools.definitions import ProposeChangeIn

pytestmark = pytest.mark.asyncio
U1 = Principal("u-1")


def day(n):
    return (C.today_ist() + timedelta(days=n)).isoformat()


@pytest_asyncio.fixture
async def env(monkeypatch):
    import server
    import push
    db = AsyncMongoMockClient()["tss_test"]
    C.db = db
    server.db = db
    HP.db = db
    PT.db = PP.db = db
    ts = C.now_iso()
    await db.users.insert_many([{"id": "u-1", "name": "Asha", "mobile": "+911111111111", "role": "customer", "status": "active", "session_version": 0, "created_at": ts},
                                {"id": "u-2", "name": "Other", "mobile": "+912222222222", "role": "customer", "status": "active", "session_version": 0, "created_at": ts}])
    await db.households.insert_many([{"id": "hh", "user_id": "u-1", "name": "Home", "flat": "1", "society": "Old Society", "locality": "Sector 4", "city": "Gurugram", "pincode": "122001", "bathrooms": 3, "created_at": ts},
                                     {"id": "hh2", "user_id": "u-2", "name": "Home", "flat": "9", "society": "Their Society", "locality": "L", "city": "Gurugram", "pincode": "122002", "bathrooms": 2, "created_at": ts}])
    await db.services.insert_one({"id": "svc", "name": "Bathroom Care", "category": "Bathroom", "price": 500, "gst_rate": 18, "duration_mins": 60, "active": True, "min_units": 1, "max_units": 6, "unit_label": "bathroom", "slot_capacity": 5})
    await db.settings.insert_one({"id": "global", "platform_fee": 0, "cancel_cutoff_hours": 4, "reschedule_cutoff_hours": 4})
    # an active membership: address changes on this home used to need admin approval
    today = C.today_ist()
    await db.memberships.insert_one({"id": "m1", "user_id": "u-1", "household_id": "hh", "status": "active", "start_date": today.isoformat(), "end_date": (today + timedelta(days=29)).isoformat(), "plan_snapshot": {"name": "Premium"}})
    base = {"user_id": "u-1", "service_id": "svc", "service_name": "Bathroom Care", "household_id": "hh", "slot": "10:00", "status": "confirmed", "total": 500, "amount_paid": 500, "history": [], "created_at": ts}
    await db.bookings.insert_many([{**base, "id": "b1", "code": "TH-1", "date": day(5)}, {**base, "id": "b-soon", "code": "TH-2", "date": day(-1), "slot": "10:00"},
                                   {**base, "id": "b-other", "code": "TH-3", "user_id": "u-2", "date": day(5)}])

    async def avail(service, days=None, member=False):
        return [{"date": day(6), "slots": [{"time": "12:00", "remaining": 3}]}]
    monkeypatch.setattr(C, "availability", avail)
    monkeypatch.setattr(server, "availability", avail, raising=False)

    async def no_push(*a, **k):
        return None
    monkeypatch.setattr(push, "send_push", no_push)
    e = type("E", (), {})()
    e.db = db
    e.actions = ChatActions(db, _real_bridge(C), AuditLog(db))
    return e


async def test_address_change_on_an_active_membership_applies_on_approval_not_before(env):
    r = await env.actions.propose_change(U1, op="update_address", args={"society": "New Society", "pincode": "122003"})
    lines = {l["name"]: (l["before"], l["after"]) for l in r["proposal"]["summary"]["lines"]}
    assert lines["Society / building"] == ("Old Society", "New Society") and lines["Pincode"] == ("122001", "122003")
    assert (await env.db.households.find_one({"id": "hh"}))["society"] == "Old Society"          # proposing changed nothing
    res = await env.actions.approve(U1, r["proposal"]["proposal_id"])
    h = await env.db.households.find_one({"id": "hh"})
    assert h["society"] == "New Society" and h["pincode"] == "122003" and "pending_change" not in h and res["proposal"]["status"] == "approved"
    assert await env.db.audit_logs.count_documents({"action": "household_updated_via_tez"}) == 1


async def test_declined_or_expired_proposal_changes_nothing(env):
    r = await env.actions.propose_change(U1, op="update_address", args={"city": "Delhi"})
    await env.actions.decline(U1, r["proposal"]["proposal_id"])
    with pytest.raises(DomainError):
        await env.actions.approve(U1, r["proposal"]["proposal_id"])
    assert (await env.db.households.find_one({"id": "hh"}))["city"] == "Gurugram"


async def test_validation_and_no_change(env):
    with pytest.raises(DomainError) as e:
        await env.actions.propose_change(U1, op="update_address", args={"pincode": "12"})
    assert e.value.code == "validation"
    with pytest.raises(DomainError) as e:
        await env.actions.propose_change(U1, op="update_address", args={"city": "Gurugram"})
    assert e.value.code == "no_change"


async def test_bathroom_count_is_not_a_field_and_unknown_ops_are_refused(env):
    with pytest.raises(ValidationError):
        ProposeChangeIn(op="update_address", bathrooms=1)                    # extra fields are forbidden
    with pytest.raises(ValidationError):
        ProposeChangeIn(op="give_free_visit")
    with pytest.raises(ValidationError):
        ProposeChangeIn(op="pause_membership")
    with pytest.raises(DomainError):
        await env.actions.propose_change(U1, op="update_phone", args={"mobile": "9"})


async def test_cannot_touch_another_customers_booking_or_home(env):
    with pytest.raises(DomainError) as e:
        await env.actions.propose_change(U1, op="cancel_booking", args={"booking_id": "b-other"})
    assert e.value.code == "not_found"
    with pytest.raises(DomainError):
        await env.actions.propose_change(U1, op="update_address", args={"home_id": "hh2", "city": "Delhi"})


async def test_reschedule_uses_app_rules(env):
    r = await env.actions.propose_change(U1, op="reschedule_booking", args={"booking_id": "TH-1", "booking_date": day(6), "slot": "12:00"})
    await env.actions.approve(U1, r["proposal"]["proposal_id"])
    b = await env.db.bookings.find_one({"id": "b1"})
    assert b["date"] == day(6) and b["slot"] == "12:00"
    with pytest.raises(DomainError) as e:                                   # a visit starting in the next hours is inside the cut-off
        await env.actions.propose_change(U1, op="reschedule_booking", args={"booking_id": "b-soon", "booking_date": day(6), "slot": "12:00"})
    assert e.value.code == "not_allowed"


async def test_cancel_requests_a_refund_and_respects_cutoff(env):
    r = await env.actions.propose_change(U1, op="cancel_booking", args={"booking_id": "b1"})
    assert "refund" in r["proposal"]["summary"]["note"].lower()
    await env.actions.approve(U1, r["proposal"]["proposal_id"])
    b = await env.db.bookings.find_one({"id": "b1"})
    assert b["status"] == "cancelled" and b["refund_status"] == "requested"          # Tez requested it; it did not pay anything
    with pytest.raises(DomainError):
        await env.actions.propose_change(U1, op="cancel_booking", args={"booking_id": "b-soon"})


async def test_notes_name_and_upgrade_options(env):
    r = await env.actions.propose_change(U1, op="update_booking_notes", args={"booking_id": "b1", "notes": "Call at the gate"})
    await env.actions.approve(U1, r["proposal"]["proposal_id"])
    assert (await env.db.bookings.find_one({"id": "b1"}))["notes"] == "Call at the gate"
    r = await env.actions.propose_change(U1, op="update_profile", args={"name": "Asha Rao"})
    await env.actions.approve(U1, r["proposal"]["proposal_id"])
    assert (await env.db.users.find_one({"id": "u-1"}))["name"] == "Asha Rao"
    up = await env.actions.upgrade_options(U1)
    assert "cannot upgrade" in up["instruction"].lower() or "can't" in up["instruction"].lower() or "cannot" in up["instruction"].lower()
    assert (await env.db.memberships.find_one({"id": "m1"}))["status"] == "active"
