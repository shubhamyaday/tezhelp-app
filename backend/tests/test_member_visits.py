"""Admin live board of member visits: free vs paid, partner step, feedback, attention flags."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import admin as AD
import core
import member_visits as MV

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = AD.db = MV.db = d
    t = core.today_ist().isoformat()
    base = {"user_id": "u1", "customer_name": "Asha", "customer_mobile": "9000000001", "is_member": True, "service_name": "Bathroom Care", "slot": "10:00", "date": t,
            "created_at": core.now_iso(), "history": [{"at": core.now_iso(), "event": "created"}]}
    await d.memberships.insert_one({"id": "m1", "user_id": "u1", "plan_id": "p", "status": "active", "start_date": t, "end_date": "2099-01-01",
                                    "plan_snapshot": {"name": "Home Care"}, "entitlements": [], "visits_total": 3})
    await d.plans.insert_one({"id": "p", "free_addons_per_month": 1})
    await d.bookings.insert_many([
        {**base, "id": "b1", "code": "TH1", "status": "confirmed", "covered": True, "total": 0, "lines": [{"name": "Bathroom Care", "kind": "service", "covered": True, "amount": 0}]},
        {**base, "id": "b2", "code": "TH2", "status": "in_progress", "covered": True, "total": 590.4, "assigned_to": "p1", "assigned_name": "Ravi", "progress": "started", "free_addons": 1,
         "partner_ack": {"status": "accepted"}, "lines": [{"name": "Extra bathrooms", "kind": "extra_units", "covered": False, "amount": 590.4}]},
        {**base, "id": "b3", "code": "TH3", "status": "completed", "covered": False, "total": 295.2, "assigned_to": "p1", "assigned_name": "Ravi", "progress": "completed",
         "lines": [{"name": "Bathroom Care", "kind": "service", "covered": False, "amount": 295.2}]},
        {**base, "id": "b4", "code": "TH4", "status": "confirmed", "is_member": False, "covered": False, "total": 328, "lines": []},
    ])
    await d.reviews.insert_one({"id": "r1", "booking_id": "b3", "rating": 2, "comment": "Missed corners", "status": "pending"})
    return d


async def test_only_members_and_kinds(db):
    out = await MV.member_visits(view="today", q="", admin={})
    by = {v["code"]: v for v in out["visits"]}
    assert set(by) == {"TH1", "TH2", "TH3"}
    assert by["TH1"]["kind"] == "free" and by["TH2"]["kind"] == "free_plus_paid" and by["TH3"]["kind"] == "paid"
    assert by["TH2"]["free_addons"] == 1 and by["TH2"]["paid_lines"][0]["amount"] == 590.4


async def test_live_partner_step_and_feedback(db):
    by = {v["code"]: v for v in (await MV.member_visits(view="today", q="", admin={}))["visits"]}
    assert by["TH2"]["partner"]["name"] == "Ravi" and by["TH2"]["partner"]["step"] == "started" and by["TH2"]["partner"]["step_no"] == 3
    assert by["TH3"]["review"]["rating"] == 2
    assert by["TH1"]["membership"]["plan"] == "Home Care" and by["TH1"]["membership"]["addon_credits_left"] == 1


async def test_attention_flags_and_counts(db):
    out = await MV.member_visits(view="attention", q="", admin={})
    flags = {v["code"]: v["flags"] for v in out["visits"]}
    assert "No partner yet" in flags["TH1"] and "Low rating" in flags["TH3"]
    assert out["counts"]["unassigned"] == 1 and out["counts"]["in_progress"] == 1 and out["counts"]["avg_rating"] == 2.0


async def test_search_filters(db):
    out = await MV.member_visits(view="today", q="TH2", admin={})
    assert [v["code"] for v in out["visits"]] == ["TH2"]


async def test_admin_assigns_and_accepts_in_one_step(db):
    await db.users.insert_one({"id": "p9", "name": "Ravi Kumar", "role": "partner", "status": "active", "partner": {}})
    await db.services.insert_one({"id": "s1", "name": "Bathroom Care"})
    await db.bookings.update_one({"id": "b1"}, {"$set": {"service_id": "s1", "user_id": "u1"}})
    out = await AD.admin_update_booking("b1", AD.AdminBookingUpdate(assigned_to="p9", accept_for_partner=True), admin={"id": "a1", "role": "admin"})
    assert out["assigned_to"] == "p9" and out["partner_ack"]["status"] == "accepted" and out["partner_ack"]["by"] == "admin"
    assert any("accepted on behalf" in h["event"] for h in out["history"])
    assert await db.notifications.count_documents({"user_id": "u1", "title": "Booking TH1 updated"}) == 0     # no generic "updated" note on top


async def test_accepting_for_an_already_assigned_pending_job(db):
    await db.bookings.update_one({"id": "b1"}, {"$set": {"assigned_to": "p9", "assigned_name": "Ravi Kumar", "partner_ack": {"status": "pending"}}})
    out = await AD.admin_update_booking("b1", AD.AdminBookingUpdate(accept_for_partner=True), admin={"id": "a1", "role": "admin"})
    assert out["partner_ack"]["status"] == "accepted"


async def test_plain_assignment_still_waits_for_the_partner(db):
    await db.users.insert_one({"id": "p9", "name": "Ravi Kumar", "role": "partner", "status": "active", "partner": {}})
    out = await AD.admin_update_booking("b1", AD.AdminBookingUpdate(assigned_to="p9"), admin={"id": "a1", "role": "admin"})
    assert out["partner_ack"]["status"] == "pending"


async def test_regular_board_is_the_other_half(db):
    out = await MV.regular_visits(view="today", q="", admin={})
    assert [v["code"] for v in out["visits"]] == ["TH4"]
    v = out["visits"][0]
    assert v["kind"] == "paid" and v["membership"] is None and v["to_collect"] == 328 and v["past_completed"] == 1
    assert "No partner yet" in v["flags"]


async def test_cancelled_view(db):
    await db.bookings.update_one({"id": "b4"}, {"$set": {"status": "cancelled"}})
    out = await MV.regular_visits(view="cancelled", q="", admin={})
    assert [v["code"] for v in out["visits"]] == ["TH4"]
