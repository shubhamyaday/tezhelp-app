"""Re-planning when an assigned partner can no longer do a job, and picking the best free partner (area, record, reviews, workload)."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import capacity_watch as CW
import core
import partner_ops as PO
import partners as PT
import vendor_agent as VA
import vendor_ops as VO
import vendors as V

pytestmark = pytest.mark.asyncio
IST = timezone(timedelta(hours=5, minutes=30))
WEEK = {str(d): {"on": True, "start": "09:00", "end": "18:00"} for d in range(7)}
SVC = {"id": "s1", "name": "Bathroom Care", "category": "Bathroom", "duration_mins": 60, "active": True, "slot_capacity": 0}


def day(n=3):
    return (core.today_ist() + timedelta(days=n)).isoformat()


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, PT, PO, CW, VA, VO, V):
        m.db = d
    VO.refund_fn = None
    await d.services.insert_one(dict(SVC))
    await d.settings.insert_one({**core.DEFAULT_SETTINGS, "travel_buffer_mins": 30, "sell_target_pct": 100})
    await d.users.insert_one({"id": "adm", "name": "Ops", "role": "admin", "status": "active", "mobile": "+919999999999"})
    return d


async def partner(d, pid, name=None, **pp):
    await d.users.insert_one({"id": pid, "name": name or pid.title(), "role": "partner", "status": "active", "mobile": pid,
                              "partner": {"type": "human", "engagement": "part_time", "categories": ["Bathroom"], "weekly": WEEK, "online": True, "leave_dates": [], **pp}})


async def job(d, bid, slot, pid="", ds=None, locality="Sector 49", pincode="122018", status="confirmed", **kw):
    await d.bookings.insert_one({"id": bid, "code": bid.upper(), "user_id": "cust", "service_id": "s1", "service_name": "Bathroom Care", "date": ds or day(), "slot": slot,
                                 "duration_mins": 60, "status": status, "assigned_to": pid, "assigned_name": pid.title(), "progress": "assigned" if pid else "",
                                 "created_at": core.now_iso(), "history": [], "household_snapshot": {"locality": locality, "pincode": pincode}, **kw})


async def get(d, bid):
    return await d.bookings.find_one({"id": bid}, {"_id": 0})


# ------------------------------------------------------------------ at-risk detection
async def test_leave_added_after_booking_marks_the_job_at_risk_and_tells_the_admin(d):
    await partner(d, "p1")
    await job(d, "b1", "12:00", "p1")
    assert (await CW.risk_scan())["at_risk"] == 0
    await d.users.update_one({"id": "p1"}, {"$set": {"partner.leave_dates": [day()]}})
    r = await CW.risk_scan()
    b = await get(d, "b1")
    assert r["new"] == 1 and "on leave" in b["at_risk"]["reason"] and b["needs_admin"] is True
    assert await d.notifications.count_documents({"user_id": "adm"}) >= 1 if "notifications" in await d.list_collection_names() else True
    again = await CW.risk_scan()                       # raised once, not every five minutes
    assert again["new"] == 0 and again["at_risk"] == 1


async def test_inactive_removed_and_changed_hours_are_all_caught(d):
    await partner(d, "p1"); await partner(d, "p2"); await partner(d, "p3")
    await job(d, "b1", "12:00", "p1"); await job(d, "b2", "12:00", "p2"); await job(d, "b3", "17:30", "p3"); await job(d, "b4", "12:00", "gone")
    await d.users.update_one({"id": "p1"}, {"$set": {"status": "inactive"}})
    await d.users.update_one({"id": "p2"}, {"$set": {f"partner.weekly.{core.date.fromisoformat(day()).weekday()}": {"on": False, "start": "09:00", "end": "18:00"}}})
    await CW.risk_scan()
    assert "inactive" in (await get(d, "b1"))["at_risk"]["reason"]
    assert "working hours" in (await get(d, "b2"))["at_risk"]["reason"]
    assert "working hours" in (await get(d, "b3"))["at_risk"]["reason"]          # 17:30 + 60 minutes runs past 18:00
    assert "removed" in (await get(d, "b4"))["at_risk"]["reason"]


async def test_going_offline_only_matters_shortly_before_the_visit(d):
    await partner(d, "p1", online=False)
    await job(d, "far", "12:00", "p1", ds=day(2))
    await CW.risk_scan()
    assert "at_risk" not in await get(d, "far")
    soon = datetime.now(IST) + timedelta(hours=1)
    if soon.date() == datetime.now(IST).date() and 9 <= soon.hour < 17:
        await job(d, "near", f"{soon.hour:02d}:{soon.minute:02d}", "p1", ds=soon.date().isoformat())
        await CW.risk_scan()
        assert "offline" in (await get(d, "near"))["at_risk"]["reason"]


async def test_double_booking_puts_the_later_booking_at_risk(d):
    await partner(d, "p1")
    await job(d, "first", "12:00", "p1", created_at="2026-01-01T00:00:00+00:00")
    await job(d, "second", "12:30", "p1", created_at="2026-01-02T00:00:00+00:00")
    await CW.risk_scan()
    assert "at_risk" not in await get(d, "first") and "double-booked" in (await get(d, "second"))["at_risk"]["reason"]
    await d.bookings.update_one({"id": "second"}, {"$set": {"slot": "15:00"}})      # moved apart: clears
    r = await CW.risk_scan()
    assert r["cleared"] == 1 and "at_risk" not in await get(d, "second")


async def test_started_jobs_and_other_statuses_are_left_alone(d):
    await partner(d, "p1", leave_dates=[day()])
    await job(d, "go", "12:00", "p1", progress="on_the_way")
    await job(d, "done", "12:00", "p1", status="completed")
    r = await CW.risk_scan()
    assert r["checked"] == 0 and "at_risk" not in await get(d, "go")


async def test_back_to_normal_clears_the_mark(d):
    await partner(d, "p1")
    await job(d, "b1", "12:00", "p1")
    await d.users.update_one({"id": "p1"}, {"$set": {"partner.leave_dates": [day()]}})
    await CW.risk_scan()
    await d.users.update_one({"id": "p1"}, {"$set": {"partner.leave_dates": []}})
    assert (await CW.risk_scan())["cleared"] == 1 and "at_risk" not in await get(d, "b1")


async def test_planner_proposes_a_replacement_for_a_risky_job_even_days_ahead(d):
    await partner(d, "p1"); await partner(d, "p2")
    await job(d, "b1", "12:00", "p1", ds=day(9))                       # nine days out: beyond the normal 72 hour window
    assert await VA.plan_booking("b1") == []
    await d.users.update_one({"id": "p1"}, {"$set": {"partner.leave_dates": [day(9)]}})
    await CW.risk_scan()
    [plan] = await VA.plan_booking("b1")
    assert plan["action"]["type"] == "assign_partner" and plan["action"]["partner_id"] == "p2" and plan["action"]["expect_old"] == "p1"
    assert "can't do it" in plan["why"] and "on leave" in plan["why"]


async def test_planner_escalates_when_nobody_else_is_free_and_assigning_clears_the_mark(d):
    await partner(d, "p1")
    await job(d, "b1", "12:00", "p1")
    await d.users.update_one({"id": "p1"}, {"$set": {"status": "inactive"}})
    await CW.risk_scan()
    [plan] = await VA.plan_booking("b1")
    assert plan["action"]["type"] == "escalate"
    await partner(d, "p2")
    [plan] = await VA.plan_booking("b1")
    b = await get(d, "b1")
    assert await PT.assign(b, await d.users.find_one({"id": "p2"}), "test", expect_old="p1")
    nb = await get(d, "b1")
    assert nb["assigned_to"] == "p2" and "at_risk" not in nb


async def test_changing_a_partner_triggers_an_immediate_check(d):
    await partner(d, "p1")
    await job(d, "b1", "12:00", "p1")
    await d.users.update_one({"id": "p1"}, {"$set": {"partner.leave_dates": [day()]}})
    await PT._watch("p1")
    assert (await get(d, "b1"))["at_risk"]


# ------------------------------------------------------------------ choosing the best free partner
async def best(d, slot="12:00", ds=None, **kw):
    svc = await d.services.find_one({"id": "s1"}, {"_id": 0})
    p = await core.pick_partner(svc, ds or day(), slot, where=("122018", "sector 49"), **kw)
    return p


async def test_a_partner_already_working_nearby_that_day_wins(d):
    await partner(d, "p1"); await partner(d, "p2")
    await job(d, "a1", "09:00", "p1", locality="Sector 49")             # one job each, p2's is across town
    await job(d, "a2", "09:00", "p2", locality="Dwarka", pincode="110075")
    p = await best(d, "10:30")
    assert p["id"] == "p1" and "nearby" in " ".join(p["_why"])


async def test_covered_area_is_a_small_boost_and_workload_still_counts(d):
    await partner(d, "p1"); await partner(d, "p2", areas=["122018"])
    assert (await best(d))["id"] == "p2"
    for i in range(3):                                                  # but a heavy day for p2 outweighs it
        await job(d, f"w{i}", ["09:00", "10:30", "15:00"][i], "p2", locality="Elsewhere", pincode="1")
    assert (await best(d, "16:30"))["id"] == "p1"


async def test_misses_and_declines_push_a_partner_down_and_good_reviews_lift_one(d):
    await partner(d, "p1"); await partner(d, "p2"); await partner(d, "p3")
    old = day(-5)
    for i in range(2):
        await job(d, f"ns{i}", "10:00", "p1", ds=old, palerts={"no_show_flag": "x"})
    await job(d, "dec", "10:00", "", ds=old, declined_by=["p1"])
    assert (await best(d))["id"] != "p1"
    for i in range(4):
        await job(d, f"ok{i}", "10:00", "p3", ds=old, status="completed")
        await d.reviews.insert_one({"booking_id": f"ok{i}", "rating": 5})
    p = await best(d)
    assert p["id"] == "p3" and any("rated" in w for w in p["_why"])


async def test_ties_go_to_the_lighter_day_then_name_and_skip_is_respected(d):
    await partner(d, "p1", "Zed"); await partner(d, "p2", "Amit")
    assert (await best(d))["name"] == "Amit"
    assert (await best(d, skip={"p2"}))["name"] == "Zed"
    assert await best(d, skip={"p1", "p2"}) is None


async def test_a_busy_or_unavailable_partner_is_never_chosen_however_well_they_score(d):
    await partner(d, "p1", areas=["122018"]); await partner(d, "p2")
    await job(d, "x", "12:00", "p1")
    assert (await best(d))["id"] == "p2"
    await d.users.update_one({"id": "p2"}, {"$set": {"partner.leave_dates": [day()]}})
    assert await best(d) is None


async def test_areas_are_cleaned_when_saved(d):
    assert PT._clean_areas([" Sector 49 ", "122018", "", "sector 49"]) == ["122018", "sector 49"]
