"""24-hour warranty: Tez triages first, a scheduled free visit is created only if the problem remains."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import core
import crew_jobs as J
import vendor_ops as O
import vendors as V
import warranty as W

pytestmark = pytest.mark.asyncio
CUST = {"id": "c1", "name": "Cust", "role": "customer"}
CREW = {"id": "k1", "name": "Mohan", "role": "partner", "partner": {"type": "crew", "vendor_id": "v1"}}


def ago(h):
    return V._iso(datetime.now(timezone.utc) - timedelta(hours=h))


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, V, O, W, J):
        m.db = d
    await d.users.insert_many([{"id": "a1", "role": "admin", "status": "active", "name": "A", "mobile": "2"}, {"id": "v1", "role": "partner", "status": "active", "name": "V", "mobile": "1", "partner": {"type": "vendor"}}])
    await d.te_requests.insert_one({"_id": "r1", "customer_id": "c1", "category": "plumbing", "status": "completed"})
    await d.vendor_leads.insert_one({"id": "l1", "request_id": "r1", "vendor_id": "v1", "crew_id": "k1", "crew_name": "Mohan", "status": "work_done", "done_at": ago(2), "progress": "completed", "photos": [{"kind": "after", "url": "x"}], "otp": {"used": True}})
    return d


async def test_next_slot_is_in_working_hours():
    for h in range(24):
        dd, t = W.next_slot(datetime(2026, 12, 3, h, 20, tzinfo=O.IST))
        assert 9 <= int(t[:2]) < 17, (h, t)
        assert datetime.fromisoformat(f"{dd}T{t}").replace(tzinfo=O.IST) >= datetime(2026, 12, 3, h, 20, tzinfo=O.IST) + timedelta(hours=4)


async def test_old_redo_endpoint_needs_triage_first(d):
    with pytest.raises(HTTPException) as e:
        await V.request_redo("l1", V.RedoIn(reason="not working"), CUST)
    assert e.value.status_code == 409


async def test_fixed_by_tez_creates_no_visit(d):
    s = await W.start("l1", W.StartIn(issue="leak"), CUST)
    assert s["tips"] and s["state"] == "triage"
    out = await W.answer("l1", W.AnswerIn(fixed=True), CUST)
    l = await d.vendor_leads.find_one({"id": "l1"})
    assert out["state"] == "resolved" and l["status"] == "work_done" and l["warranty"]["status"] == "resolved"


async def test_unresolved_creates_scheduled_visit_for_same_crew(d):
    await W.start("l1", W.StartIn(issue="leak", details="under the sink"), CUST)
    out = await W.answer("l1", W.AnswerIn(fixed=False), CUST)
    l = await d.vendor_leads.find_one({"id": "l1"})
    assert out["state"] == "escalated" and out["scheduled"] and not out["needs_admin"]
    assert l["status"] == "redo_requested" and l["schedule"]["by"] == "system" and l["crew_id"] == "k1" and l["progress"] == "assigned" and l["redo_count"] == 1
    # crew travel, arrive and finish with no new code
    await J.progress("l1", J.ProgressIn(step="on_the_way"), CREW) if False else None
    await d.vendor_leads.update_one({"id": "l1"}, {"$set": {"schedule.start_at": V._iso(datetime.now(timezone.utc) - timedelta(minutes=5))}})
    await J.progress("l1", J.ProgressIn(step="on_the_way"), CREW)
    await J.progress("l1", J.ProgressIn(step="arrived"), CREW)
    v = await J.progress("l1", J.ProgressIn(step="completed"), CREW)
    assert v["status"] == "completed" and (await d.vendor_leads.find_one({"id": "l1"}))["status"] == "work_done"


async def test_second_claim_goes_to_admin_not_auto_scheduled(d):
    await d.vendor_leads.update_one({"id": "l1"}, {"$set": {"redo_count": 1}})
    await W.start("l1", W.StartIn(issue="other"), CUST)
    out = await W.answer("l1", W.AnswerIn(fixed=False), CUST)
    l = await d.vendor_leads.find_one({"id": "l1"})
    assert out["needs_admin"] is True and l["needs_admin"] is True and not l.get("schedule")


async def test_window_closed_and_not_my_job(d):
    await d.vendor_leads.update_one({"id": "l1"}, {"$set": {"done_at": ago(30)}})
    with pytest.raises(HTTPException) as e:
        await W.start("l1", W.StartIn(issue="leak"), CUST)
    assert e.value.status_code == 410
    with pytest.raises(HTTPException) as e:
        await W.start("l1", W.StartIn(issue="leak"), {"id": "zz", "role": "customer"})
    assert e.value.status_code == 404


async def test_vendor_can_propose_new_warranty_time_and_customer_accepts(d):
    await W.start("l1", W.StartIn(issue="leak"), CUST)
    await W.answer("l1", W.AnswerIn(fixed=False), CUST)
    lead = await d.vendor_leads.find_one({"id": "l1"})
    day = (datetime.now(O.IST) + timedelta(days=2)).date().isoformat()
    await O.propose(lead, O.SlotIn(date=day, time="15:00"), "vendor")
    lead = await d.vendor_leads.find_one({"id": "l1"})
    await O.respond(lead, True, "customer")
    l = await d.vendor_leads.find_one({"id": "l1"})
    assert l["status"] == "redo_requested" and l["schedule"]["date"] == day and l["schedule"]["time"] == "15:00"
