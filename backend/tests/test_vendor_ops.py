"""Scheduling, reschedules, cancellations, no-shows, refunds and the timers for vendor jobs."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from fastapi import HTTPException

import vendor_ops as VO
from tests.test_vendors import ADMIN, CUST, STRANGER, VD, book, db, make_vendor, quoted  # noqa: F401  (db is the shared fixture)

pytestmark = pytest.mark.asyncio
UTC = timezone.utc


@pytest_asyncio.fixture
async def env(db):  # noqa: F811
    VO.db = db
    VO.refund_fn = None
    return db


def iso(d):
    return d.isoformat().replace("+00:00", "Z")


def day(offset_days: int):
    return (datetime.now(UTC) + timedelta(days=offset_days)).astimezone(VO.IST).date().isoformat()


async def booked(db, amount=2000):
    a, la = await quoted(db, "9811111111", "Cool Air", amount)
    await book(db, la)
    return a, la


async def set_schedule(db, la, start: datetime, window=120):
    s = {"date": "x", "time": "10:00", "start_at": iso(start), "end_at": iso(start + timedelta(minutes=window)), "window_mins": window, "by": "vendor", "at": iso(datetime.now(UTC))}
    await db.vendor_leads.update_one({"id": la}, {"$set": {"schedule": s, "alerts": {}}})


async def notes(db, user_id=None):
    q = {"user_id": user_id} if user_id else {}
    return [n["title"] for n in await db.notifications.find(q).to_list(200)]


# ------------------------------------------------------------ scheduling
async def test_both_sides_must_agree_a_time(env):
    db = env
    a, la = await booked(db)
    t1 = day(3)
    await VO.vendor_propose(la, VO.SlotIn(date=t1, time="10:00"), a)
    assert (await db.vendor_leads.find_one({"id": la})).get("schedule") is None          # not booked until the customer agrees
    with pytest.raises(HTTPException) as e:                                              # you can't accept your own proposal
        await VO.vendor_respond(la, VO.RespondIn(accept=True), a)
    assert e.value.status_code == 403
    out = await VO.customer_respond(la, VO.RespondIn(accept=True), CUST)
    assert out["schedule"]["date"] == t1 and out["proposal"] is None
    lead = await db.vendor_leads.find_one({"id": la})
    assert lead["otp"]["expires_at"] > lead["schedule"]["end_at"]                        # code now lives around the visit
    assert (await db.te_requests.find_one({"_id": "TZR1"}))["scheduled_for"].startswith(datetime.fromisoformat(t1).strftime("%a"))
    # customer wants a change: the old time stays until the vendor says yes
    await VO.customer_propose(la, VO.SlotIn(date=day(4), time="14:00"), CUST)
    assert (await db.vendor_leads.find_one({"id": la}))["schedule"]["date"] == t1
    await VO.vendor_respond(la, VO.RespondIn(accept=False), a)
    assert (await db.vendor_leads.find_one({"id": la}))["schedule"]["date"] == t1
    await VO.customer_propose(la, VO.SlotIn(date=day(4), time="14:00"), CUST)
    await VO.vendor_respond(la, VO.RespondIn(accept=True), a)
    lead = await db.vendor_leads.find_one({"id": la})
    assert lead["schedule"]["date"] == day(4) and lead["reschedules"] == 1
    kinds = [e["kind"] for e in await db.case_events.find({"lead_id": la}).to_list(100)]
    assert {"schedule_proposed", "scheduled", "schedule_declined", "rescheduled"} <= set(kinds)


async def test_schedule_guards(env):
    db = env
    a, la = await booked(db)
    for bad in (VO.SlotIn(date=day(0), time="00:01"), VO.SlotIn(date=day(40), time="10:00")):
        with pytest.raises(HTTPException) as e:
            await VO.customer_propose(la, bad, CUST)
        assert e.value.status_code == 400
    with pytest.raises(HTTPException):
        await VO.customer_propose(la, VO.SlotIn(date="2026-99-99", time="10:00"), CUST)
    with pytest.raises(HTTPException) as e:                                              # strangers can't touch it
        await VO.customer_propose(la, VO.SlotIn(date=day(3), time="10:00"), STRANGER)
    assert e.value.status_code == 404
    with pytest.raises(HTTPException):                                                   # nothing to answer
        await VO.customer_respond(la, VO.RespondIn(accept=True), CUST)
    # max reschedules
    for i in range(4):
        who, whom = (VO.vendor_propose, VO.customer_respond) if i % 2 == 0 else (VO.customer_propose, VO.vendor_respond)
        await (who(la, VO.SlotIn(date=day(3 + i), time="10:00"), a if who is VO.vendor_propose else CUST))
        await (whom(la, VO.RespondIn(accept=True), CUST if whom is VO.customer_respond else a))
    with pytest.raises(HTTPException) as e:
        await VO.vendor_propose(la, VO.SlotIn(date=day(10), time="10:00"), a)
    assert e.value.status_code == 409


# ------------------------------------------------------------ cancellation and refunds
async def test_customer_cancellation_policy_and_refund_approval(env):
    db = env
    a, la = await booked(db)
    t = await VO.customer_cancel_terms(la, CUST)
    assert t["free"] and t["refund_inr"] == 2300                                          # no time agreed yet: free
    await set_schedule(db, la, datetime.now(UTC) + timedelta(hours=5))                    # visit is close
    t = await VO.customer_cancel_terms(la, CUST)
    assert not t["free"] and t["fee_inr"] == 575 and t["refund_inr"] == 1725              # 25% of 2300
    await set_schedule(db, la, datetime.now(UTC) + timedelta(hours=48))
    assert (await VO.customer_cancel_terms(la, CUST))["free"]
    with pytest.raises(HTTPException):
        await VO.customer_cancel_terms(la, STRANGER)
    out = await VO.customer_cancel(la, VO.ReasonIn(reason="Plans changed, sorry"), CUST)
    assert out["refund_inr"] == 2300
    lead = await db.vendor_leads.find_one({"id": la})
    assert lead["status"] == "cancelled" and lead["refund"] == {"status": "pending", "due_inr": 2300.0, "fee_inr": 0.0} and lead["needs_admin"]
    assert (await db.te_requests.find_one({"_id": "TZR1"}))["status"] == "cancelled"
    row = (await VD.cases(ADMIN))[0]
    assert row["stage"] == "cancelled" and row["needs_attention"]                          # shows up for the admin with the refund waiting
    with pytest.raises(HTTPException):                                                    # can't cancel twice
        await VO.customer_cancel(la, VO.ReasonIn(reason="again please"), CUST)
    # no money moves until an admin approves
    await db.orders.insert_one({"id": "ord1", "user_id": "cust", "amount": 2300, "status": "PAID", "razorpay_payment_id": "pay_1"})
    await db.vendor_leads.update_one({"id": la}, {"$set": {"payment.order_id": "ord1"}})
    calls = []

    async def fake(pid, paise, receipt):
        calls.append((pid, paise))
        return {"id": "rfnd_1"}
    VO.refund_fn = fake
    assert calls == []
    with pytest.raises(HTTPException):
        await VO.approve_refund(la, VO.RefundIn(amount_inr=9999), ADMIN)               # more than paid
    r = await VO.approve_refund(la, VO.RefundIn(amount_inr=2000), ADMIN)               # admin may refund a different amount
    assert r["amount_inr"] == 2000 and calls == [("pay_1", 200000)]
    with pytest.raises(HTTPException) as e:                                               # never twice
        await VO.approve_refund(la, VO.RefundIn(), ADMIN)
    assert e.value.status_code == 409 and len(calls) == 1
    assert (await db.vendor_leads.find_one({"id": la}))["refund"]["status"] == "refunded"


async def test_failed_refund_goes_back_to_pending(env):
    db = env
    a, la = await booked(db)
    await VO.customer_cancel(la, VO.ReasonIn(reason="Plans changed, sorry"), CUST)
    await db.orders.insert_one({"id": "ord1", "user_id": "cust", "amount": 2300, "status": "PAID", "razorpay_payment_id": "pay_1"})
    await db.vendor_leads.update_one({"id": la}, {"$set": {"payment.order_id": "ord1"}})

    async def boom(*a):
        raise RuntimeError("gateway down")
    VO.refund_fn = boom
    with pytest.raises(HTTPException) as e:
        await VO.approve_refund(la, VO.RefundIn(), ADMIN)
    assert e.value.status_code == 502
    assert (await db.vendor_leads.find_one({"id": la}))["refund"]["status"] == "pending"


async def test_vendor_cancel_reopens_other_quotes_and_hurts_completion_rate(env):
    db = env
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    b, lb = await quoted(db, "9822222222", "Chill Fix", 2600)
    await book(db, la)
    assert (await db.vendor_leads.find_one({"id": lb}))["status"] == "lost"
    await VO.vendor_cancel(la, VO.ReasonIn(reason="Technician unwell today"), a)
    lead = await db.vendor_leads.find_one({"id": la})
    assert lead["status"] == "vendor_cancelled" and lead["refund"]["due_inr"] == 2300 and lead["refund"]["status"] == "pending"
    assert (await db.vendor_leads.find_one({"id": lb}))["status"] == "quoted"             # the customer's other quote is back
    r = await db.te_requests.find_one({"_id": "TZR1"})
    assert r["approval"] is None and r["provider"] is None and r["status"] == "sourcing"
    out = await VD.my_quotes("TZR1", CUST)
    assert out["job"] is None and [c["vendor_name"] for c in out["quotes"]] == ["Chill Fix"] and out["reopened"]
    assert out["closed"][0]["status"] == "vendor_cancelled" and out["closed"][0]["refund"]["due_inr"] == 2300
    assert (await VD.vendor_stats(a["id"]))["completion_rate"] == 0                       # counts against them
    # and the customer can book the other one
    await VD.apply_quote_order({"id": "ord9", "user_id": "cust", "amount": 2990, "intent": {"lead_id": lb, "quote": (await db.vendor_leads.find_one({"id": lb}))["quote"]}})
    assert (await db.vendor_leads.find_one({"id": lb}))["status"] == "won"


async def test_started_jobs_cannot_be_cancelled_and_admin_marks_no_show(env):
    db = env
    a, la = await booked(db)
    await VO.mark_no_show(la, VO.ReasonIn(reason="Nobody came, customer waited 2 hours"), ADMIN)
    lead = await db.vendor_leads.find_one({"id": la})
    assert lead["status"] == "no_show" and lead["refund"]["due_inr"] == 2300
    assert (await VD.vendor_stats(a["id"]))["completion_rate"] == 0
    b, lb = await booked_second(db)
    await VD.start_job(lb, VD.StartIn(otp=VD.otp_code(lb, 1)), b)
    for fn in (lambda: VO.customer_cancel(lb, VO.ReasonIn(reason="Changed my mind"), CUST), lambda: VO.vendor_cancel(lb, VO.ReasonIn(reason="Changed my mind"), b)):
        with pytest.raises(HTTPException) as e:
            await fn()
        assert e.value.status_code in (404, 409)


async def booked_second(db):
    await db.te_requests.update_one({"_id": "TZR1"}, {"$set": {"status": "sourcing", "approval": None}})
    b = await make_vendor(db, mobile="9855555555", name="Chill Fix")
    await VD.create_leads("TZR1", [b["id"]], "admin", "Ops")
    lid = (await db.vendor_leads.find_one({"request_id": "TZR1", "vendor_id": b["id"]}))["id"]
    await VD.send_quote(lid, VD.QuoteIn(amount_inr=1000, note="Basic service"), b)
    await VD.apply_quote_order({"id": "ord-b", "user_id": "cust", "amount": 1150, "intent": {"lead_id": lid, "quote": (await db.vendor_leads.find_one({"id": lid}))["quote"]}})
    return b, lid


# ------------------------------------------------------------ timers
async def test_delay_ladder_fires_once_each(env):
    db = env
    a, la = await booked(db)
    base = datetime.now(UTC)
    await set_schedule(db, la, base - timedelta(hours=4))                                 # window ended 2h... adjust below
    end = base - timedelta(hours=2)
    out = await VO.job_tick(end + timedelta(minutes=5))
    assert out == {} or "late_ping" not in out                                            # inside the grace period: nothing yet
    out = await VO.job_tick(end + timedelta(minutes=16))
    assert out.get("late_ping") == 1 and not (await db.vendor_leads.find_one({"id": la})).get("needs_admin")
    assert (await VO.job_tick(end + timedelta(minutes=17))) == {}                           # same step never repeats
    out = await VO.job_tick(end + timedelta(minutes=31))
    assert out.get("late_escalate") == 1 and (await db.vendor_leads.find_one({"id": la}))["needs_admin"]
    out = await VO.job_tick(end + timedelta(minutes=61))
    assert out.get("no_show_flag") == 1
    assert (await VO.job_tick(end + timedelta(minutes=90))) == {}
    kinds = [e["kind"] for e in await db.case_events.find({"lead_id": la}).to_list(100)]
    assert {"delay", "delay_escalated", "no_show_flag"} <= set(kinds)
    assert (await db.vendor_leads.find_one({"id": la}))["status"] == "won"               # timers flag; they never decide
    assert (await db.vendor_leads.find_one({"id": la})).get("refund") is None            # and never touch money
    await VO.resolve_flag(la, VO.ResolveIn(note="Called vendor, on the way"), ADMIN)
    assert not (await db.vendor_leads.find_one({"id": la}))["needs_admin"]


async def test_visit_reminders_and_unscheduled_nudges(env):
    db = env
    a, la = await booked(db)
    now = datetime.now(UTC)
    paid = datetime.fromisoformat((await db.vendor_leads.find_one({"id": la}))["payment"]["paid_at"].replace("Z", "+00:00"))
    assert (await VO.job_tick(paid + timedelta(minutes=30))) == {}
    assert (await VO.job_tick(paid + timedelta(hours=3))).get("sched_missing") == 1
    assert (await VO.job_tick(paid + timedelta(hours=13))).get("sched_missing_admin") == 1
    assert (await db.vendor_leads.find_one({"id": la}))["needs_admin"]
    await set_schedule(db, la, now + timedelta(hours=20))
    assert (await VO.job_tick(now)).get("remind_24h") == 1
    assert (await VO.job_tick(now + timedelta(hours=1))) == {}
    assert (await VO.job_tick(now + timedelta(hours=18.5))).get("remind_2h") == 1


async def test_vendor_silence_proposal_stall_and_auto_confirm(env):
    db = env
    v = await make_vendor(db, mobile="9877777777", name="Silent Co")
    await VD.create_leads("TZR1", [v["id"]], "admin", "Ops")
    lid = (await db.vendor_leads.find_one({"vendor_id": v["id"]}))["id"]
    t0 = datetime.fromisoformat((await db.vendor_leads.find_one({"id": lid}))["created_at"].replace("Z", "+00:00"))
    assert (await VO.job_tick(t0 + timedelta(hours=1))) == {}
    assert (await VO.job_tick(t0 + timedelta(hours=4))).get("rfq_remind") == 1
    assert (await VO.job_tick(t0 + timedelta(hours=7))).get("rfq_escalate") == 1
    assert (await db.vendor_leads.find_one({"id": lid}))["needs_admin"]
    # booked job: unanswered proposal, then completed work that nobody confirms
    a, la = await booked(db)
    await VO.vendor_propose(la, VO.SlotIn(date=day(3), time="10:00"), a)
    t1 = datetime.fromisoformat((await db.vendor_leads.find_one({"id": la}))["schedule_proposal"]["at"].replace("Z", "+00:00"))
    assert (await VO.job_tick(t1 + timedelta(hours=7))).get("sched_remind") == 1
    assert (await VO.job_tick(t1 + timedelta(hours=25))).get("sched_escalate") == 1
    await VO.customer_respond(la, VO.RespondIn(accept=True), CUST)
    await VD.start_job(la, VD.StartIn(otp=VD.otp_code(la, 1)), a)
    await VD.post_update(la, VD.UpdateIn(text="Finished the job", done=True), a)
    d0 = datetime.fromisoformat((await db.vendor_leads.find_one({"id": la}))["done_at"].replace("Z", "+00:00"))
    assert (await VO.job_tick(d0 + timedelta(hours=3))).get("feedback_nudge") == 1
    assert (await db.vendor_leads.find_one({"id": la}))["status"] == "work_done"
    assert (await VO.job_tick(d0 + timedelta(hours=25))).get("auto_confirm") == 1
    lead = await db.vendor_leads.find_one({"id": la})
    assert lead["status"] == "confirmed" and lead["auto_confirmed"]
    assert (await VO.job_tick(d0 + timedelta(hours=30))) == {}


async def test_policy_can_be_changed_by_admin(env):
    db = env
    a, la = await booked(db)
    await set_schedule(db, la, datetime.now(UTC) + timedelta(hours=30))
    assert (await VO.customer_cancel_terms(la, CUST))["free"]
    await db.settings.update_one({"id": "global"}, {"$set": {"vendor_policy": {"free_cancel_hours": 48, "late_cancel_fee_pct": 10}}}, upsert=True)
    t = await VO.customer_cancel_terms(la, CUST)
    assert not t["free"] and t["fee_inr"] == 230.0


async def test_two_admins_approving_at_once_refund_once(env):
    import asyncio
    db = env
    a, la = await booked(db)
    await VO.customer_cancel(la, VO.ReasonIn(reason="Plans changed, sorry"), CUST)
    await db.orders.insert_one({"id": "ord1", "user_id": "cust", "amount": 2300, "status": "PAID", "razorpay_payment_id": "pay_1"})
    await db.vendor_leads.update_one({"id": la}, {"$set": {"payment.order_id": "ord1"}})
    calls = []

    async def slow(pid, paise, receipt):
        calls.append(paise)
        await asyncio.sleep(0.05)
        return {"id": "rfnd_1"}
    VO.refund_fn = slow
    res = await asyncio.gather(VO.approve_refund(la, VO.RefundIn(), ADMIN), VO.approve_refund(la, VO.RefundIn(), ADMIN), return_exceptions=True)
    assert len(calls) == 1 and sum(isinstance(r, HTTPException) for r in res) == 1
