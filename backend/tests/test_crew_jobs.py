"""Crew run a vendor's job through the same steps as TezHelp's own partners."""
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
import crew as C
import crew_jobs as J
import partners as P
import vendors as V

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
VENDOR = {"id": "v1", "name": "Sharma", "role": "partner", "partner": {"type": "vendor", "vendor": {"business_name": "Sharma", "verification": {"status": "verified"}}}}


@pytest_asyncio.fixture
async def env():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = C.db = P.db = J.db = V.db = d
    await d.users.insert_many([{**VENDOR, "status": "active", "mobile": "9000000010"}, {**ADMIN, "status": "active", "mobile": "9000000099"},
                               {"id": "c1", "name": "Cust", "role": "customer", "status": "active", "mobile": "9000000001"}])
    crew = await C.add_crew(C.CrewIn(name="Mohan Kumar", mobile="9111111111", pin="1234"), VENDOR)
    await d.te_requests.insert_one({"_id": "r1", "customer_id": "c1", "category": "plumbing", "description": "Leak", "status": "confirmed"})
    await d.vendor_leads.insert_one({"id": "l1", "request_id": "r1", "vendor_id": "v1", "status": "won", "booking_code": "VSABC", "otp": V.new_otp_state(), "photos": [], "updates": []})
    return d, await d.users.find_one({"id": crew["id"]})


async def test_vendor_assigns_only_own_crew_and_crew_must_accept(env):
    d, crew = env
    await J.vendor_assign("l1", J.AssignIn(crew_id=crew["id"]), VENDOR)
    other = {**VENDOR, "id": "v2"}
    with pytest.raises(HTTPException) as e:
        await J.vendor_assign("l1", J.AssignIn(crew_id=crew["id"]), other)      # another vendor's lead
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        await J.progress("l1", J.ProgressIn(step="on_the_way"), crew)
    assert e.value.status_code == 409           # not accepted yet
    v = await J.accept("l1", crew)
    assert v["ack"] == "accepted"
    jobs = await P.partner_jobs(crew)
    assert "l1" in [j["id"] for k in ("today", "upcoming", "recent") for j in jobs[k]]


async def test_full_flow_with_code_and_photos(env):
    d, crew = env
    await J.admin_assign("l1", J.AssignIn(crew_id=crew["id"], accept=True), ADMIN)
    await J.progress("l1", J.ProgressIn(step="on_the_way"), crew)
    await J.progress("l1", J.ProgressIn(step="arrived"), crew)
    with pytest.raises(HTTPException) as e:
        await J.progress("l1", J.ProgressIn(step="started", otp=V.otp_code("l1", 1)), crew)
    assert "before photo" in e.value.detail
    await d.vendor_leads.update_one({"id": "l1"}, {"$push": {"photos": {"kind": "before", "url": "/u/b.jpg"}}})
    with pytest.raises(HTTPException) as e:
        await J.progress("l1", J.ProgressIn(step="started", otp="000000"), crew)
    assert e.value.status_code == 400
    v = await J.progress("l1", J.ProgressIn(step="started", otp=V.otp_code("l1", 1)), crew)
    assert v["status"] == "in_progress" and (await d.vendor_leads.find_one({"id": "l1"}))["status"] == "started"
    with pytest.raises(HTTPException) as e:
        await J.progress("l1", J.ProgressIn(step="completed"), crew)
    assert "after photo" in e.value.detail
    await d.vendor_leads.update_one({"id": "l1"}, {"$push": {"photos": {"kind": "after", "url": "/u/a.jpg"}}})
    v = await J.progress("l1", J.ProgressIn(step="completed"), crew)
    assert v["status"] == "completed" and (await d.vendor_leads.find_one({"id": "l1"}))["status"] == "work_done"


async def test_five_wrong_codes_lock_and_flag(env):
    d, crew = env
    await J.admin_assign("l1", J.AssignIn(crew_id=crew["id"], accept=True), ADMIN)
    await J.progress("l1", J.ProgressIn(step="on_the_way"), crew)
    await J.progress("l1", J.ProgressIn(step="arrived"), crew)
    await d.vendor_leads.update_one({"id": "l1"}, {"$push": {"photos": {"kind": "before", "url": "/u/b.jpg"}}})
    for _ in range(5):
        with pytest.raises(HTTPException):
            await J.progress("l1", J.ProgressIn(step="started", otp="111111"), crew)
    with pytest.raises(HTTPException) as e:
        await J.progress("l1", J.ProgressIn(step="started", otp=V.otp_code("l1", 1)), crew)
    assert e.value.status_code == 423 and (await d.vendor_leads.find_one({"id": "l1"}))["needs_admin"] is True


async def test_other_crew_cannot_touch_job_and_decline_returns_it(env):
    d, crew = env
    await J.vendor_assign("l1", J.AssignIn(crew_id=crew["id"]), VENDOR)
    stranger = {**crew, "id": "zzz"}
    with pytest.raises(HTTPException) as e:
        await J.accept("l1", stranger)
    assert e.value.status_code == 404
    await J.decline("l1", J.DeclineIn(reason="I am unwell"), crew)
    l = await d.vendor_leads.find_one({"id": "l1"})
    assert "crew_id" not in l and l["needs_admin"] is True


async def test_cannot_reassign_once_arrived(env):
    d, crew = env
    await J.admin_assign("l1", J.AssignIn(crew_id=crew["id"], accept=True), ADMIN)
    await J.progress("l1", J.ProgressIn(step="on_the_way"), crew)
    await J.progress("l1", J.ProgressIn(step="arrived"), crew)
    with pytest.raises(HTTPException) as e:
        await J.vendor_assign("l1", J.AssignIn(crew_id=crew["id"]), VENDOR)
    assert e.value.status_code == 409
