"""Bookings desk: one list, allocation state, risk, recurring-plan gaps, filters and health."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import timedelta

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import admin as AD
import booking_desk as BD
import core
import member_visits as MV

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "adm", "name": "Ops", "role": "admin"}


def day(n):
    return (core.today_ist() + timedelta(days=n)).isoformat()


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = AD.db = MV.db = BD.db = d
    base = {"customer_name": "Asha", "customer_mobile": "9000000001", "service_name": "Bathroom Care", "slot": "23:59", "created_at": core.now_iso(),
            "history": [{"at": core.now_iso(), "event": "created"}], "lines": [], "household_snapshot": {"flat": "4B", "locality": "Vasant Vihar"}}
    await d.users.insert_many([{"id": "p1", "name": "Ravi", "mobile": "9111111111", "role": "partner", "status": "active"},
                               {"id": "c1", "name": "Asha", "mobile": "9000000001", "role": "customer", "status": "active"}])
    await d.bookings.insert_many([
        {**base, "id": "b1", "code": "M1", "user_id": "u1", "is_member": True, "status": "confirmed", "covered": True, "total": 0, "date": day(0)},                       # member, free, nobody, today
        {**base, "id": "b2", "code": "R1", "user_id": "u2", "is_member": False, "status": "confirmed", "covered": False, "total": 590, "date": day(5)},                  # regular, paid, nobody, later
        {**base, "id": "b3", "code": "R2", "user_id": "u2", "is_member": False, "status": "confirmed", "covered": False, "total": 590, "date": day(0), "assigned_to": "p1",
         "assigned_name": "Ravi", "progress": "assigned", "partner_ack": {"status": "accepted"}, "frequency": "weekly", "series_id": "s1"},                                 # fine, recurring
        {**base, "id": "b4", "code": "R3", "user_id": "u2", "is_member": False, "status": "confirmed", "covered": False, "total": 590, "date": day(1), "assigned_to": "p1",
         "assigned_name": "Ravi", "progress": "assigned", "partner_ack": {"status": "pending"}},                                                                       # awaiting accept
        {**base, "id": "b5", "code": "R4", "user_id": "u2", "is_member": False, "status": "pending_payment", "covered": False, "total": 590, "date": day(2)},
        {**base, "id": "b6", "code": "R5", "user_id": "u2", "is_member": False, "status": "completed", "covered": False, "total": 590, "date": day(-1), "assigned_to": "p1", "assigned_name": "Ravi", "progress": "completed"},
        {**base, "id": "b7", "code": "R6", "user_id": "u2", "is_member": False, "status": "cancelled", "covered": False, "total": 590, "date": day(1)},
    ])
    return d


def by_code(out):
    return {v["code"]: v for v in out["bookings"]}


async def test_every_booking_in_one_list_with_types_and_allocation(db):
    out = await BD.build_desk(view="all")
    b = by_code(out)
    assert set(b) == {"M1", "R1", "R2", "R3", "R4", "R5", "R6"}
    assert b["M1"]["tags"] == {"member": True, "pay": "free", "recurring": False} and b["M1"]["alloc"] == "unassigned"
    assert b["R1"]["tags"]["member"] is False and b["R1"]["tags"]["pay"] == "paid"
    assert b["R2"]["tags"]["recurring"] is True and b["R2"]["alloc"] == "allocated" and b["R2"]["partner"]["name"] == "Ravi" and b["R2"]["partner"]["mobile"] == "9111111111"
    assert b["R3"]["alloc"] == "awaiting_accept" and b["R5"]["alloc"] == "done"
    assert b["M1"]["home"]["flat"] == "4B"


async def test_nothing_unallocated_is_missed_whatever_the_date(db):
    out = await BD.build_desk(view="allocation")
    codes = [v["code"] for v in out["bookings"]]
    assert "M1" in codes and "R1" in codes and "R3" in codes          # today, five days out and not-accepted are all listed
    assert "R2" not in codes and "R4" not in codes                     # allocated / unpaid are not allocation problems
    assert codes.index("M1") < codes.index("R3")                       # unassigned before awaiting-accept
    by = by_code(out)
    assert by["M1"]["risk"] == "critical" and by["R1"]["risk"] == "warn"   # member and same-day are critical, five days out is a warning


async def test_attention_orders_critical_first_and_health_reflects_it(db):
    out = await BD.build_desk(view="attention")
    levels = [v["risk"] for v in out["bookings"]]
    assert levels == sorted(levels, key=lambda x: BD.RANK[x]) and levels[0] == "critical"
    h = out["health"]
    assert h["level"] == "red" and h["unallocated"] == 2 and h["awaiting_accept"] == 1 and h["payment_due"] == 1
    assert 0 <= h["allocation_pct"] <= 100 and out["counts"]["allocation"] == 3


async def test_filters_combine(db):
    assert {v["code"] for v in (await BD.build_desk(view="all", kind="member"))["bookings"]} == {"M1"}
    assert {v["code"] for v in (await BD.build_desk(view="all", pay="free"))["bookings"]} == {"M1"}
    assert {v["code"] for v in (await BD.build_desk(view="all", freq="recurring"))["bookings"]} == {"R2"}
    assert {v["code"] for v in (await BD.build_desk(view="all", partner="p1"))["bookings"]} == {"R2", "R3", "R5"}
    assert {v["code"] for v in (await BD.build_desk(view="all", day=day(5)))["bookings"]} == {"R1"}
    assert [v["code"] for v in (await BD.build_desk(view="all", q="R3"))["bookings"]] == ["R3"]


async def test_week_strip_and_partner_load(db):
    out = await BD.build_desk(view="today")
    assert len(out["strip"]) == 7 and out["strip"][0]["total"] >= 2 and out["strip"][0]["unallocated"] == 1
    assert out["partners"][0]["name"] == "Ravi"


async def test_recurring_plan_gaps_and_unscheduled_visits_are_surfaced(db):
    await db.booking_series.insert_many([
        {"id": "s2", "user_id": "u3", "household_id": "h", "service_id": "svc", "service_name": "Kitchen Care", "frequency": "weekly", "interval_days": 7, "slot": "10:00", "last_date": day(-6), "status": "active"},
        {"id": "s3", "user_id": "u4", "household_id": "h", "service_id": "svc", "service_name": "Bathroom Care", "frequency": "weekly", "interval_days": 7, "slot": "10:00", "last_date": day(-1), "status": "active"}])
    await db.home_visit_tasks.insert_one({"id": "t1", "kind": "series_visit", "series_id": "s3", "user_id": "u4", "title": "Bathroom Care (every week)", "status": "needs_scheduling", "date": None, "slot": None})
    out = await BD.build_desk(view="attention")
    kinds = {x["id"]: x for x in out["series"]}
    assert kinds["t1"]["kind"] == "series_task" and kinds["t1"]["risk"] == "critical"
    assert kinds["s2"]["kind"] == "series_gap"                         # overdue plan with no next visit at all
    assert out["health"]["level"] == "red" and out["counts"]["attention"] >= 2


async def test_nudge_only_works_on_a_proposed_visit(db):
    await db.home_visit_tasks.insert_many([{"id": "t2", "kind": "series_visit", "user_id": "u4", "title": "Bathroom Care", "status": "proposed", "date": day(2), "slot": "10:00"},
                                           {"id": "t3", "kind": "series_visit", "user_id": "u4", "title": "Bathroom Care", "status": "needs_scheduling", "date": None, "slot": None}])
    assert (await BD.nudge_task("t2", ADMIN))["ok"]
    for tid in ("t3", "nope"):
        with pytest.raises(HTTPException):
            await BD.nudge_task(tid, ADMIN)
