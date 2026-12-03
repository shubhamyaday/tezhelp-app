"""Our own (human) partners on a booking: acceptance, declines, timers, and Tez replacing a partner."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException

import partner_ops as PO
import partners as PT
import vendor_agent as VA
import vendor_ops as VO
import vendors as VD
from tests.test_vendors import ADMIN, db  # noqa: F401

pytestmark = pytest.mark.asyncio
IST = timezone(timedelta(hours=5, minutes=30))
WEEK = {str(d): {"on": True, "start": "00:00", "end": "23:59"} for d in range(7)}


@pytest_asyncio.fixture
async def env(db):  # noqa: F811
    for m in (PO, VA, VO, PT):
        m.db = db
    VO.refund_fn = None
    await db.services.insert_one({"id": "s1", "name": "Bathroom Care", "category": "Bathroom", "duration_mins": 30, "active": True})
    return db


async def human(db, mobile, name):
    c = await PT.create_partner(PT.PartnerIn(name=name, mobile=mobile, pin="1234", categories=["Bathroom"], weekly=WEEK, salary_monthly=30000), ADMIN)
    return await db.users.find_one({"id": c["id"]})


def when(hours: float):
    dt = datetime.now(IST) + timedelta(hours=hours)
    return dt.date().isoformat(), f"{dt.hour:02d}:{dt.minute:02d}"


async def booking(db, hours=26, partner=None, code="TH-1", **kw):
    d, t = when(hours)
    b = {"id": f"b-{code}", "code": code, "user_id": "cust", "service_id": "s1", "service_name": "Bathroom Care", "date": d, "slot": t, "duration_mins": 30,
         "status": "confirmed", "assigned_to": "", "history": [], "household_snapshot": {"locality": "Vasant Vihar"}, **kw}
    await db.bookings.insert_one(b)
    if partner:
        await PT.assign(b, partner, "test")
    return await db.bookings.find_one({"id": b["id"]}, {"_id": 0})


def at(b, minutes_after_start):
    return VO.slot_start(b["date"], b["slot"]) + timedelta(minutes=minutes_after_start)


async def notes(db, uid, title=None):
    q = {"user_id": uid, **({"title": title} if title else {})}
    return await db.notifications.count_documents(q)


async def test_new_assignment_must_be_accepted_and_customer_hears_once(env):
    db = env
    ravi = await human(db, "9811111111", "Ravi Kumar")
    b = await booking(db, partner=ravi)
    assert b["partner_ack"]["status"] == "pending" and PT.job_view(b)["ack"] == "pending"
    assert await notes(db, ravi["id"], "New job assigned") == 1
    out = await PO.accept_job(b["id"], ravi)
    assert out["ack"] == "accepted"
    await PO.accept_job(b["id"], ravi)                                                       # second tap changes nothing
    assert await notes(db, "cust", "Your TezHelp partner is confirmed") == 1


async def test_jobs_assigned_before_acceptance_existed_count_as_accepted(env):
    db = env
    ravi = await human(db, "9811111111", "Ravi Kumar")
    b = await booking(db, assigned_to=ravi["id"], assigned_name="Ravi Kumar", progress="assigned")
    assert PT.job_view(b)["ack"] == "accepted"
    out = await PO.partner_tick(datetime.now(timezone.utc) + timedelta(hours=3))
    assert not any(k.startswith("ack") for k in out)


async def test_decline_unassigns_flags_and_excludes_that_partner(env):
    db = env
    ravi = await human(db, "9811111111", "Ravi Kumar")
    b = await booking(db, partner=ravi)
    with pytest.raises(HTTPException) as e0:                                                 # someone else's job
        await PO.decline_job(b["id"], PO.DeclineIn(reason="not mine"), await human(db, "9822222222", "Other Oma"))
    assert e0.value.status_code == 404
    await PO.decline_job(b["id"], PO.DeclineIn(reason="Family emergency"), ravi)
    row = await db.bookings.find_one({"id": b["id"]})
    assert row["assigned_to"] == "" and row["declined_by"] == [ravi["id"]] and row["needs_admin"] and row["partner_ack"] is None
    assert await notes(db, "adm", "Booking needs attention") == 1
    with pytest.raises(HTTPException) as e:                                                  # no longer theirs
        await PO.decline_job(b["id"], PO.DeclineIn(reason="again"), ravi)
    assert e.value.status_code == 404


async def test_cannot_decline_once_on_the_way(env):
    db = env
    ravi = await human(db, "9811111111", "Ravi Kumar")
    b = await booking(db, partner=ravi)
    await db.bookings.update_one({"id": b["id"]}, {"$set": {"progress": "on_the_way"}})
    with pytest.raises(HTTPException) as e:
        await PO.decline_job(b["id"], PO.DeclineIn(reason="can't"), ravi)
    assert e.value.status_code == 409 and (await db.bookings.find_one({"id": b["id"]}))["assigned_to"] == ravi["id"]


async def test_unanswered_assignment_gets_a_reminder_then_a_flag_each_once(env):
    db = env
    ravi = await human(db, "9811111111", "Ravi Kumar")
    b = await booking(db, hours=30, partner=ravi)
    asked = datetime.fromisoformat(b["partner_ack"]["asked_at"].replace("Z", "+00:00"))
    assert (await PO.partner_tick(asked + timedelta(minutes=10))).get("ack_remind", 0) == 0
    assert (await PO.partner_tick(asked + timedelta(minutes=35))).get("ack_remind") == 1
    assert (await PO.partner_tick(asked + timedelta(minutes=36))).get("ack_remind", 0) == 0
    assert (await PO.partner_tick(asked + timedelta(minutes=100))).get("ack_escalate") == 1
    assert (await PO.partner_tick(asked + timedelta(minutes=101))).get("ack_escalate", 0) == 0
    assert (await db.bookings.find_one({"id": b["id"]}))["needs_admin"]
    assert await notes(db, ravi["id"], "Please accept your job") == 1 and await notes(db, "adm", "Booking needs attention") == 1


async def test_lateness_steps_and_on_the_way_suppresses_them(env):
    db = env
    ravi = await human(db, "9811111111", "Ravi Kumar")
    b = await booking(db, hours=0.5, partner=ravi)
    await PO.accept_job(b["id"], ravi)
    assert (await PO.partner_tick(at(b, 5))).get("late_ping", 0) == 0
    assert (await PO.partner_tick(at(b, 16))).get("late_ping") == 1
    out = await PO.partner_tick(at(b, 31))
    assert out.get("late_escalate") == 1 and await notes(db, "cust", "Your partner is running late") == 1
    assert (await PO.partner_tick(at(b, 62))).get("no_show_flag") == 1
    assert (await PO.partner_tick(at(b, 70))) .get("no_show_flag", 0) == 0
    other = await booking(db, hours=0.5, partner=ravi, code="TH-2")
    await db.bookings.update_one({"id": other["id"]}, {"$set": {"progress": "on_the_way"}})
    out = await PO.partner_tick(at(other, 90))
    assert not any(k in out for k in ("late_ping", "late_escalate", "no_show_flag"))


async def test_unassigned_booking_is_flagged_once_inside_the_window_only(env):
    db = env
    near = await booking(db, hours=20)
    far = await booking(db, hours=200, code="TH-2")
    out = await PO.partner_tick(datetime.now(timezone.utc))
    assert out.get("unassigned") == 1
    assert (await db.bookings.find_one({"id": near["id"]}))["needs_admin"] and not (await db.bookings.find_one({"id": far["id"]})).get("needs_admin")
    assert (await PO.partner_tick(datetime.now(timezone.utc))).get("unassigned", 0) == 0


async def test_agent_proposes_the_lightest_free_partner_and_skips_decliners(env):
    db = env
    busy = await human(db, "9811111111", "Busy Bee")
    gone = await human(db, "9833333333", "Declined Dev")                                      # listed first, so only the exclusion keeps them out
    free = await human(db, "9822222222", "Free Fran")
    other_day = await booking(db, hours=26, partner=busy, code="TH-0")
    b = await booking(db, hours=26.6, code="TH-1", declined_by=[gone["id"]])
    await VA.scan()
    d = next(x for x in await db.agent_drafts.find({"scope": "booking", "status": "pending"}).to_list(20) if x["rid"] == b["id"])
    assert d["action"]["type"] == "assign_partner" and d["action"]["partner_id"] == free["id"]


async def test_approving_assigns_clears_the_flag_and_asks_the_partner_to_accept(env):
    db = env
    fran = await human(db, "9822222222", "Free Fran")
    b = await booking(db, hours=26, needs_admin=True)
    await VA.scan()
    d = next(x for x in await db.agent_drafts.find({"scope": "booking", "status": "pending"}).to_list(20) if x["rid"] == b["id"])
    out = await VA.decide(d["id"], ADMIN, True)
    row = await db.bookings.find_one({"id": b["id"]})
    assert row["assigned_to"] == fran["id"] and row["partner_ack"]["status"] == "pending" and not row["needs_admin"]
    assert "Tez, approved by Ops" in row["history"][-1]["event"] and await notes(db, "cust", "Your TezHelp partner is assigned") == 1


async def test_replacing_a_partner_who_never_answered(env):
    db = env
    ravi = await human(db, "9811111111", "Ravi Kumar")
    fran = await human(db, "9822222222", "Free Fran")
    await db.users.update_one({"id": fran["id"]}, {"$set": {"partner.online": False}})
    b = await booking(db, hours=26, partner=ravi)
    await VA.scan()
    assert not [x for x in await db.agent_drafts.find({"scope": "booking"}).to_list(20)]               # nothing wrong yet
    await db.users.update_one({"id": fran["id"]}, {"$set": {"partner.online": True}})
    await db.bookings.update_one({"id": b["id"]}, {"$set": {"palerts.ack_escalate": "x"}})
    await VA.scan()
    d = next(x for x in await db.agent_drafts.find({"scope": "booking", "status": "pending"}).to_list(20))
    assert d["action"]["expect_old"] == ravi["id"] and d["action"]["partner_id"] == fran["id"]
    await VA.decide(d["id"], ADMIN, True)
    row = await db.bookings.find_one({"id": b["id"]})
    assert row["assigned_to"] == fran["id"] and ravi["id"] in row["declined_by"]
    assert await notes(db, ravi["id"], "Job reassigned") == 1 and await notes(db, "cust", "Your TezHelp partner has changed") == 1


async def test_draft_is_refused_if_a_person_already_changed_the_partner(env):
    db = env
    ravi = await human(db, "9811111111", "Ravi Kumar")
    fran = await human(db, "9822222222", "Free Fran")
    b = await booking(db, hours=26, partner=ravi)
    await db.bookings.update_one({"id": b["id"]}, {"$set": {"palerts.ack_escalate": "x"}})
    await VA.scan()
    d = next(x for x in await db.agent_drafts.find({"scope": "booking", "status": "pending"}).to_list(20))
    await PT.assign(await db.bookings.find_one({"id": b["id"]}, {"_id": 0}), fran, "admin")          # admin did it by hand meanwhile
    with pytest.raises(HTTPException) as e:
        await VA.decide(d["id"], ADMIN, True)
    assert e.value.status_code == 409
    assert (await db.bookings.find_one({"id": b["id"]}))["assigned_to"] == fran["id"]


async def test_swap_guard_stops_two_changes_at_once(env):
    db = env
    ravi = await human(db, "9811111111", "Ravi Kumar")
    a = await human(db, "9822222222", "Anil A")
    c = await human(db, "9833333333", "Chitra C")
    b = await booking(db, hours=26, partner=ravi)
    r1 = await PT.assign(b, a, "x", expect_old=ravi["id"])
    r2 = await PT.assign(b, c, "x", expect_old=ravi["id"])
    assert (r1, r2) == (True, False) and (await db.bookings.find_one({"id": b["id"]}))["assigned_to"] == a["id"]


async def test_no_free_partner_escalates_instead_of_guessing(env):
    db = env
    b = await booking(db, hours=26)
    await VA.scan()
    d = next(x for x in await db.agent_drafts.find({"scope": "booking", "status": "pending"}).to_list(20))
    assert d["action"]["type"] == "escalate"
    await VA.decide(d["id"], ADMIN, True)
    assert any("asked the team" in h["event"] for h in (await db.bookings.find_one({"id": b["id"]}))["history"])


async def test_assigning_a_partner_can_be_automatic_but_only_if_switched_on(env):
    db = env
    fran = await human(db, "9822222222", "Free Fran")
    b = await booking(db, hours=26)
    assert (await VA.scan())["auto"] == 0 and (await db.bookings.find_one({"id": b["id"]}))["assigned_to"] == ""
    await VA.set_autonomy(VA.AutonomyIn(actions=["assign_partner"]), ADMIN)
    assert (await VA.scan())["auto"] >= 1
    row = await db.bookings.find_one({"id": b["id"]})
    assert row["assigned_to"] == fran["id"]
    assert (await VA.scan())["auto"] == 0


async def test_bookings_far_in_the_future_or_long_past_get_no_drafts(env):
    db = env
    await human(db, "9822222222", "Free Fran")
    await booking(db, hours=300, code="FAR")
    await booking(db, hours=-8, code="OLD")
    await VA.scan()
    assert not await db.agent_drafts.find({"scope": "booking"}).to_list(5)


async def test_planner_itself_ignores_bookings_outside_the_window(env):
    db = env
    await human(db, "9822222222", "Free Fran")
    far = await booking(db, hours=100, code="FAR2")                                           # beyond the 72 hour window
    near = await booking(db, hours=30, code="NEAR")
    assert await VA.plan_booking(far["id"]) == []
    assert len(await VA.plan_booking(near["id"])) == 1
