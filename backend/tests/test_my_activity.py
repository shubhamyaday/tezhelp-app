"""Customer activity feed: both booking sources, live stages, approvals, 24h window."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "ma_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import timedelta

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core
import features as FX
import my_activity as MA

pytestmark = pytest.mark.asyncio
U = {"id": "u1", "name": "Asha", "role": "customer"}


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["ma_test"]
    core.db = MA.db = FX.db = d
    await d.settings.insert_one({"id": "global", "features": {"tez_ai": True, "vendor_marketplace": True}})
    return d


def day(n):
    return (core.today_ist() + timedelta(days=n)).isoformat()


async def test_stages_and_sources(db):
    base = {"user_id": "u1", "service_name": "Bathroom Care", "slot": "10:00", "date": day(0), "status": "confirmed"}
    await db.bookings.insert_many([{**base, "id": "b1", "code": "A"}, {**base, "id": "b2", "code": "B", "assigned_to": "p", "assigned_name": "Ravi"},
                                   {**base, "id": "b3", "code": "C", "assigned_to": "p", "progress": "on_the_way"}, {**base, "id": "b4", "code": "D", "progress": "arrived", "assigned_to": "p"},
                                   {**base, "id": "b5", "code": "E", "status": "in_progress", "assigned_to": "p"}, {**base, "id": "b6", "code": "F", "status": "completed"}])
    r = await MA.build(U)
    lab = {x["id"]: x["stage"]["label"] for x in r["upcoming"] + r["past"]}
    assert lab == {"b1": "Confirmed, finding your partner", "b2": "Partner allocated", "b3": "On the way", "b4": "Reached", "b5": "In progress", "b6": "Completed"}
    assert [x["id"] for x in r["past"]] == ["b6"]
    assert r["counts"] == {"tezhelp": 6, "marketplace": 0}


async def test_marketplace_job_quotes_and_approvals(db):
    st = core.now() + timedelta(hours=5)
    await db.te_requests.insert_many([{"_id": "R1", "customer_id": "u1", "category": "ac_repair", "description": "x", "status": "confirmed", "created_at": core.now()},
                                      {"_id": "R2", "customer_id": "u1", "category": "painting", "description": "y", "status": "quote_pending", "created_at": core.now()}])
    await db.vendor_leads.insert_many([
        {"id": "L1", "request_id": "R1", "vendor_id": "v1", "status": "won", "booking_code": "TH-1", "schedule": {"start_at": st.isoformat()}, "crew_name": "Imran", "progress": "assigned", "crew_id": "c"},
        {"id": "L2", "request_id": "R2", "vendor_id": "v1", "status": "quoted", "quote": {"amount_inr": 900}},
        {"id": "L3", "request_id": "R2", "vendor_id": "v2", "status": "quoted", "quote": {"amount_inr": 800}}])
    await db.bookings.insert_one({"id": "b1", "user_id": "u1", "service_name": "Deep clean", "slot": "09:00", "date": day(0), "status": "pending_payment", "code": "Z"})
    r = await MA.build(U)
    m = next(x for x in r["upcoming"] if x["source"] == "marketplace")
    assert m["stage"]["label"] == "Provider allocated" and m["href"] == "/te-requests?id=R1"
    kinds = [a["kind"] for a in r["approvals"]]
    assert kinds == ["payment", "quote"] and "2 quotes" in r["approvals"][1]["title"]
    assert any(x["id"] == "L1" for x in r["soon"])                      # starts in 5 hours


async def test_unscheduled_job_asks_for_a_time_and_work_done_asks_to_confirm(db):
    await db.te_requests.insert_many([{"_id": "R1", "customer_id": "u1", "category": "plumbing", "description": "x", "status": "confirmed", "created_at": core.now()},
                                      {"_id": "R2", "customer_id": "u1", "category": "electrical", "description": "y", "status": "confirmed", "created_at": core.now()}])
    await db.vendor_leads.insert_many([{"id": "L1", "request_id": "R1", "vendor_id": "v1", "status": "won"},
                                       {"id": "L2", "request_id": "R2", "vendor_id": "v1", "status": "work_done", "schedule": {"start_at": core.now().isoformat()}}])
    r = await MA.build(U)
    assert sorted(a["kind"] for a in r["approvals"]) == ["confirm", "schedule"]


async def test_far_future_not_in_soon_and_other_users_hidden(db):
    await db.bookings.insert_many([{"id": "b1", "user_id": "u1", "service_name": "S", "slot": "10:00", "date": day(3), "status": "confirmed", "code": "A"},
                                   {"id": "b2", "user_id": "other", "service_name": "S", "slot": "10:00", "date": day(0), "status": "confirmed", "code": "B"}])
    r = await MA.build(U)
    assert r["soon"] == [] and len(r["upcoming"]) == 1


async def test_cancelled_request_shows_no_quote_approval_and_closes_leads(db):
    await db.te_requests.insert_one({"_id": "R1", "customer_id": "u1", "category": "ac_repair", "description": "x", "status": "cancelled", "created_at": core.now()})
    await db.vendor_leads.insert_many([{"id": "L1", "request_id": "R1", "vendor_id": "v1", "status": "quoted", "quote": {"amount_inr": 900}},
                                       {"id": "L2", "request_id": "R1", "vendor_id": "v2", "status": "open"}])
    r = await MA.build(U)
    assert r["approvals"] == []
    assert {l["status"] for l in await db.vendor_leads.find({}).to_list(10)} == {"lost"}


async def test_launch_mode_hides_marketplace_quotes_and_proposals_but_keeps_bookings(db):
    await db.settings.update_one({"id": "global"}, {"$set": {"features": {"tez_ai": False, "vendor_marketplace": False}}})
    await db.te_requests.insert_one({"_id": "R1", "customer_id": "u1", "category": "ac_repair", "description": "x", "status": "confirmed", "created_at": core.now()})
    await db.vendor_leads.insert_one({"id": "L1", "request_id": "R1", "vendor_id": "v1", "status": "quoted", "quote": {"amount_inr": 900}})
    await db.te_proposals.insert_one({"id": "p1", "customer_id": "u1", "status": "pending", "summary": "x", "created_at": core.now(), "expires_at": core.now() + timedelta(hours=1)})
    await db.bookings.insert_one({"id": "b1", "user_id": "u1", "service_name": "Deep clean", "slot": "09:00", "date": day(2), "status": "confirmed", "code": "Z"})
    r = await MA.build(U)
    assert r["approvals"] == [] and r["counts"] == {"tezhelp": 1, "marketplace": 0} and len(r["upcoming"]) == 1
