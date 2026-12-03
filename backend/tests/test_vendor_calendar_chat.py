"""Vendor calendar/availability and vendor messaging."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from fastapi import HTTPException

import vendor_calendar as VC
import vendor_chat as VM
import vendor_ops as VO
from tests.test_vendors import CUST, VD, book, db, make_vendor, quoted  # noqa: F401

pytestmark = pytest.mark.asyncio
IST = timezone(timedelta(hours=5, minutes=30))
ALLDAYS = {d: ["09:00", "17:00"] for d in VC.DAYS}


@pytest_asyncio.fixture
async def env(db):  # noqa: F811
    VC.db = VM.db = VO.db = db
    VO.refund_fn = None
    return db


def tomorrow():
    return (datetime.now(IST) + timedelta(days=2)).date().isoformat()


async def test_no_hours_means_no_restriction(env):
    v, lid = await quoted(env, "9811111111", "Cool Air", 2000)
    assert await VC.open_slots(v["id"]) is None and await VC.slot_ok(v["id"], tomorrow(), "03:00")


async def test_hours_blocks_and_tezhelp_jobs_shape_open_slots(env):
    v, lid = await quoted(env, "9811111111", "Cool Air", 2000)
    await VC.set_availability(VC.HoursIn(working_hours=ALLDAYS, slot_mins=120), v)
    d = tomorrow()
    day = next(x for x in await VC.open_slots(v["id"], 5) if x["date"] == d)
    assert day["times"] == ["09:00", "11:00", "13:00", "15:00"]
    await VC.add_block(VC.BlockIn(date=d, start="11:00", end="13:00", note="Job from another app"), v)
    day = next(x for x in await VC.open_slots(v["id"], 5) if x["date"] == d)
    assert "11:00" not in day["times"] and "09:00" in day["times"]
    # a TezHelp job appears on the calendar by itself and removes its slot
    await book(env, lid)
    await VO.propose(await env.vendor_leads.find_one({"id": lid}), VO.SlotIn(date=d, time="13:00"), "customer")
    cal = await VC.my_calendar(30, v)
    assert any(j["lead_id"] == lid and j["time"] == "13:00" and j["tentative"] for j in cal["jobs"])
    assert "13:00" not in next(x for x in cal["open_slots"] if x["date"] == d)["times"]


async def test_customer_cannot_pick_a_blocked_time(env):
    v, lid = await quoted(env, "9811111111", "Cool Air", 2000)
    await VC.set_availability(VC.HoursIn(working_hours=ALLDAYS, slot_mins=120), v)
    d = tomorrow()
    await VC.add_block(VC.BlockIn(date=d, start="09:00", end="17:00"), v)
    lead = await book(env, lid)
    with pytest.raises(HTTPException) as e:
        await VO.propose(lead, VO.SlotIn(date=d, time="09:00"), "customer")
    assert e.value.status_code == 409
    out = await VC.job_slots(lid, 14, CUST)
    assert out["restricted"] and all(x["date"] != d for x in out["days"])


async def test_block_reports_clash_and_can_be_removed(env):
    v, lid = await quoted(env, "9811111111", "Cool Air", 2000)
    await VC.set_availability(VC.HoursIn(working_hours=ALLDAYS), v)
    d = tomorrow()
    lead = await book(env, lid)
    await VO.propose(lead, VO.SlotIn(date=d, time="09:00"), "customer")
    r = await VC.add_block(VC.BlockIn(date=d, start="09:00", end="10:00"), v)
    assert r["clashes_with_tezhelp_jobs"]
    await VC.remove_block(r["block"]["id"], v)
    with pytest.raises(HTTPException):
        await VC.remove_block(r["block"]["id"], v)


async def test_bad_hours_rejected(env):
    v, _ = await quoted(env, "9811111111", "Cool Air", 2000)
    with pytest.raises(HTTPException):
        await VC.set_availability(VC.HoursIn(working_hours={"mon": ["18:00", "09:00"]}), v)


async def test_messages_both_ways_and_notifications(env):
    v, lid = await quoted(env, "9811111111", "Cool Air", 2000)
    lead = await env.vendor_leads.find_one({"id": lid})
    m = await VM.post(lead, "tez", "Customer says the AC is on the 3rd floor, no lift.", "Tez")
    assert m["from"] == "tez"
    assert await env.notifications.find_one({"user_id": v["id"], "title": {"$regex": "Tez messaged"}})
    await VM.vendor_send(lid, VM.MessageIn(text="Thanks, I will bring the long ladder."), v)
    assert await env.notifications.find_one({"user_id": "cust", "title": "Your provider sent a message"})
    assert [x["from"] for x in (await VM.customer_thread(lid, CUST))["messages"]] == ["tez", "vendor"]
    assert len((await VM.vendor_thread(lid, v))["messages"]) == 2


async def test_no_contact_details_before_booking_but_fine_after(env):
    v, lid = await quoted(env, "9811111111", "Cool Air", 2000)
    lead = await env.vendor_leads.find_one({"id": lid})
    for bad in ("call me on 98111 22233", "mail me at raj@example.com"):
        with pytest.raises(HTTPException):
            await VM.post(lead, "vendor", bad)
    booked = await book(env, lid)
    assert (await VM.post(booked, "vendor", "My number is 9811122233"))["text"]


async def test_other_customer_cannot_read_thread(env):
    v, lid = await quoted(env, "9811111111", "Cool Air", 2000)
    with pytest.raises(HTTPException):
        await VM.customer_thread(lid, {"id": "stranger", "role": "customer"})
