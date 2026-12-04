"""Operations centre: what needs the admin, who each case is waiting on, readiness checks and editable standards."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException

import ops_center as OC
import vendor_agent as VA
import vendor_ops as VO
import vendors as VD
from tests.test_vendors import ADMIN, book, db, make_vendor, quoted  # noqa: F401

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def env(db):  # noqa: F811
    OC.db = VA.db = VO.db = db
    VO.refund_fn = None
    await db.settings.update_one({"id": "global"}, {"$set": {"vendor_agent_auto": []}}, upsert=True)
    return db


def case(s, rid="TZR1"):
    return next(c for c in s["cases"] if c["request_id"] == rid)


async def test_new_request_with_no_vendors_needs_you_and_flags_coverage(env):
    await env.te_requests.update_one({"_id": "TZR1"}, {"$set": {"created_at": datetime.now(timezone.utc) - timedelta(hours=2)}})
    s = await OC.build_summary()
    c = case(s)
    assert c["stage"] == "new" and c["who"] == "you"
    assert any(n["kind"] == "unassigned" and n["rid"] == "TZR1" for n in s["needs_you"])
    cov = next(x for x in s["readiness"] if x["key"] == "coverage")
    assert not cov["ok"] and "appliance repair" in cov["fix"]


async def test_tez_on_it_when_it_may_act_on_its_own(env):
    await env.settings.update_one({"id": "global"}, {"$set": {"vendor_agent_auto": ["send_rfq"]}})
    s = await OC.build_summary()
    assert case(s)["who"] == "tez" and not any(n["rid"] == "TZR1" and n["kind"] == "unassigned" for n in s["needs_you"])


async def test_draft_becomes_the_item_and_the_case_waits_on_you(env):
    await make_vendor(env, name="Cool Air")
    await VA.scan()
    s = await OC.build_summary()
    drafts = [n for n in s["needs_you"] if n["kind"] == "draft"]
    assert len(drafts) == 1 and drafts[0]["draft_id"] and drafts[0]["skill"] == "request_quotes"
    assert case(s)["who"] == "you" and sum(1 for n in s["needs_you"] if n["rid"] == "TZR1") == 1      # not listed twice
    assert s["agent"]["pending"] == 1


async def test_waiting_on_vendor_then_customer_then_schedule(env):
    v, lid = await quoted(env, "9811111111", "Cool Air", 2000)
    s = await OC.build_summary()
    assert case(s)["stage"] == "quotes" and case(s)["who"] == "customer"
    await book(env, lid)
    c = case(await OC.build_summary())
    assert c["stage"] == "booked" and c["who"] == "customer" and "visit time" in c["note"].lower()
    await env.vendor_leads.update_one({"id": lid}, {"$set": {"awarded_at": (datetime.now(timezone.utc) - timedelta(hours=9)).isoformat().replace("+00:00", "Z")}})
    assert case(await OC.build_summary())["late"] is True                                # past the 6 hour standard


async def test_open_request_is_waiting_on_vendor_and_goes_late(env):
    v = await make_vendor(env, name="Cool Air")
    await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"]]), ADMIN)
    c = case(await OC.build_summary())
    assert c["stage"] == "sourcing" and c["who"] == "vendor" and c["late"] is False
    await env.vendor_leads.update_one({"request_id": "TZR1"}, {"$set": {"created_at": (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()}})
    assert case(await OC.build_summary())["late"] is True                                # past the 3 hour reminder standard


async def test_pending_refund_and_flag_are_urgent_items(env):
    v, lid = await quoted(env, "9811111111", "Cool Air", 2000)
    await book(env, lid)
    await env.vendor_leads.update_one({"id": lid}, {"$set": {"refund": {"status": "pending", "due_inr": 1500}, "needs_admin": True}})
    s = await OC.build_summary()
    refund = next(n for n in s["needs_you"] if n["kind"] == "refund")
    assert refund["priority"] == "urgent" and "1,500" in refund["title"]
    assert s["needs_you"][0]["kind"] == "refund"                                         # urgent sorts first
    assert not any(n["kind"] == "flagged" for n in s["needs_you"])                       # refund already covers the flag


async def test_standards_validate_and_apply_to_the_live_policy(env):
    out = await OC.set_standards(OC.StandardsIn(values={"rfq_remind_hours": 2, "rfq_escalate_hours": 4}), ADMIN)
    assert out["ok"] and (await VO.policy())["rfq_remind_hours"] == 2
    s = await OC.build_summary()
    assert next(x for x in s["standards"] if x["key"] == "rfq_remind_hours")["changed"] is True
    for bad in ({"rfq_remind_hours": 0}, {"nope": 1}, {"rfq_remind_hours": "x"}, {"rfq_remind_hours": 9, "rfq_escalate_hours": 5}, {"late_ping_mins": 60}):
        with pytest.raises(HTTPException):
            await OC.set_standards(OC.StandardsIn(values=bad), ADMIN)
    assert (await VO.policy())["rfq_remind_hours"] == 2                                  # nothing half-saved
