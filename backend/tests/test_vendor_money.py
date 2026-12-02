"""Vendor payouts and the SLA report."""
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

import reports as RP
import vendor_money as VM
import vendor_ops as VO
import vendors as VD
from tests.test_vendors import ADMIN, CUST, book, db, quoted  # noqa: F401

pytestmark = pytest.mark.asyncio
UTC = timezone.utc


def iso(d):
    return d.isoformat().replace("+00:00", "Z")


@pytest_asyncio.fixture
async def env(db):  # noqa: F811
    VM.db = RP.db = VO.db = db
    VO.refund_fn = None
    return db


async def finished(db, mobile="9811111111", name="Cool Air", amount=2000, hours_ago=30):
    """A quoted, booked, started, finished and confirmed job whose re-do window ended `hours_ago - 24` hours ago."""
    v, lid = await quoted(db, mobile, name, amount)
    await book(db, lid)
    await VD.start_job(lid, VD.StartIn(otp=VD.otp_code(lid, 1)), v)
    await VD.post_update(lid, VD.UpdateIn(text="Done", done=True), v)
    await VD.confirm_job(lid, CUST)
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"done_at": iso(datetime.now(UTC) - timedelta(hours=hours_ago))}})
    return v, lid


async def test_a_job_moves_through_the_money_states(env):
    db = env
    v, lid = await quoted(db, "9811111111", "Cool Air", 2000)
    assert (await VM.ledger(v["id"]))["jobs"] == []                               # a quote alone is not money
    await book(db, lid)
    assert (await VM.ledger(v["id"]))["jobs"][0]["state"] == "upcoming"
    await VD.start_job(lid, VD.StartIn(otp=VD.otp_code(lid, 1)), v)
    assert (await VM.ledger(v["id"]))["jobs"][0]["state"] == "in_progress"
    await VD.post_update(lid, VD.UpdateIn(text="Done", done=True), v)
    assert (await VM.ledger(v["id"]))["jobs"][0]["state"] == "awaiting_customer"
    await VD.confirm_job(lid, CUST)
    j = (await VM.ledger(v["id"]))["jobs"][0]
    assert j["state"] == "hold_redo" and j["ready_at"]                              # waits out the 24 hour re-do window
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"done_at": iso(datetime.now(UTC) - timedelta(hours=25))}})
    assert (await VM.ledger(v["id"]))["jobs"][0]["state"] == "due"


async def test_the_vendor_is_owed_their_quote_not_the_customer_price_and_never_sees_the_margin(env):
    db = env
    v, lid = await finished(db)
    lg = await VM.ledger(v["id"])
    assert lg["due_inr"] == 2000.0 and lg["jobs"][0]["customer_paid_inr"] == 2300.0
    mine = await VM.my_earnings(v)
    assert mine["due_inr"] == 2000.0 and "customer_paid_inr" not in str(mine) and "2300" not in str(mine) and "quote_inr" not in str(mine)


async def test_marking_paid_records_it_once_and_tells_the_vendor(env):
    db = env
    v, lid = await finished(db)
    body = VM.PayoutIn(vendor_id=v["id"], reference="UTR123456", method="upi", idempotency_key="key-0001")
    p = await VM.mark_paid(body, ADMIN)
    assert p["amount_inr"] == 2000.0 and p["jobs"][0]["lead_id"] == lid
    assert (await db.vendor_leads.find_one({"id": lid}))["payout"]["id"] == p["id"]
    assert (await VM.ledger(v["id"]))["jobs"][0]["state"] == "paid" and (await VM.ledger(v["id"]))["due_inr"] == 0
    again = await VM.mark_paid(body, ADMIN)                                          # a double click
    assert again["id"] == p["id"] and again["repeat"] and await db.vendor_payouts.count_documents({}) == 1
    with pytest.raises(HTTPException) as e:                                          # a new click with nothing due
        await VM.mark_paid(VM.PayoutIn(vendor_id=v["id"], reference="UTR999", method="upi", idempotency_key="key-0002"), ADMIN)
    assert e.value.status_code == 409
    assert await db.notifications.count_documents({"user_id": v["id"], "title": "Payment sent"}) == 1


async def test_two_clicks_at_once_pay_the_job_only_once(env):
    db = env
    v, lid = await finished(db)
    b = VM.PayoutIn(vendor_id=v["id"], reference="UTR1", method="bank", idempotency_key="key-same1")
    res = await asyncio.gather(VM.mark_paid(b, ADMIN), VM.mark_paid(b, ADMIN), return_exceptions=True)
    assert await db.vendor_payouts.count_documents({}) == 1
    assert sum(1 for r in res if isinstance(r, dict)) >= 1 and (await db.vendor_leads.find_one({"id": lid}))["payout"]["amount_inr"] == 2000.0


async def test_jobs_inside_the_redo_window_or_with_a_refund_waiting_are_not_paid(env):
    db = env
    v, lid = await finished(db, hours_ago=2)                                         # still inside the 24 hours
    with pytest.raises(HTTPException):
        await VM.mark_paid(VM.PayoutIn(vendor_id=v["id"], reference="UTR1", method="upi", idempotency_key="key-0003"), ADMIN)
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"done_at": iso(datetime.now(UTC) - timedelta(hours=40)), "refund": {"status": "pending", "due_inr": 500}}})
    assert (await VM.ledger(v["id"]))["jobs"][0]["state"] == "hold_refund"
    with pytest.raises(HTTPException):
        await VM.mark_paid(VM.PayoutIn(vendor_id=v["id"], reference="UTR1", method="upi", idempotency_key="key-0004"), ADMIN)


async def test_a_partly_refunded_job_pays_the_vendor_their_share_of_what_was_kept(env):
    db = env
    v, lid = await finished(db)
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"refund": {"status": "refunded", "amount_inr": 1150.0}}})        # half of 2300
    assert (await VM.ledger(v["id"]))["due_inr"] == 1000.0


async def test_adjustments_are_settled_in_the_next_payout_and_cannot_push_it_negative(env):
    db = env
    v, lid = await finished(db)
    a = await VM.add_adjustment(VM.AdjustIn(vendor_id=v["id"], amount_inr=-500, reason="Damaged a tile, agreed deduction"), ADMIN)
    assert (await VM.ledger(v["id"]))["net_due_inr"] == 1500.0
    big = await VM.add_adjustment(VM.AdjustIn(vendor_id=v["id"], amount_inr=-5000, reason="Wrong entry, will remove"), ADMIN)
    with pytest.raises(HTTPException) as e:
        await VM.mark_paid(VM.PayoutIn(vendor_id=v["id"], reference="UTR1", method="upi", idempotency_key="key-0005"), ADMIN)
    assert e.value.status_code == 409
    assert "payout" not in await db.vendor_leads.find_one({"id": lid})                # nothing was left half-claimed
    assert await db.vendor_adjustments.count_documents({"status": "open"}) == 2
    await VM.remove_adjustment(big["id"], ADMIN)
    p = await VM.mark_paid(VM.PayoutIn(vendor_id=v["id"], reference="UTR2", method="upi", idempotency_key="key-0006"), ADMIN)
    assert p["amount_inr"] == 1500.0 and p["adjustments"][0]["id"] == a["id"]
    with pytest.raises(HTTPException):
        await VM.remove_adjustment(a["id"], ADMIN)                                    # settled ones can't be deleted


async def test_a_refund_after_the_vendor_was_paid_is_recovered_next_time(env):
    db = env
    v, lid = await finished(db)
    await VM.mark_paid(VM.PayoutIn(vendor_id=v["id"], reference="UTR1", method="upi", idempotency_key="key-0007"), ADMIN)
    lead = await db.vendor_leads.find_one({"id": lid})
    await db.orders.insert_one({"id": lead["payment"]["order_id"], "status": "PAID", "razorpay_payment_id": "pay_1", "amount": 2300.0})
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"refund": {"status": "pending", "due_inr": 1150.0, "fee_inr": 0}}})

    async def fake_refund(pid, paise, receipt):
        return {"id": "rf_1"}
    VO.refund_fn = fake_refund
    await VO.approve_refund(lid, VO.RefundIn(), ADMIN)
    adj = await db.vendor_adjustments.find({"kind": "clawback"}).to_list(5)
    assert len(adj) == 1 and adj[0]["amount_inr"] == -1000.0 and adj[0]["status"] == "open"
    await VM.clawback(await db.vendor_leads.find_one({"id": lid}), 1150.0)           # asking again changes nothing
    assert await db.vendor_adjustments.count_documents({"kind": "clawback"}) == 1
    assert (await VM.ledger(v["id"]))["net_due_inr"] == -1000.0


async def test_offline_bookings_and_unknown_methods_are_not_paid_here(env):
    db = env
    v, lid = await quoted(db, "9811111111", "Cool Air", 2000)
    await VD.award(lid, ADMIN)                                                        # booked by the team, paid directly: no TezHelp payment
    assert (await VM.ledger(v["id"]))["jobs"] == []
    with pytest.raises(HTTPException) as e:
        await VM.mark_paid(VM.PayoutIn(vendor_id=v["id"], reference="UTR1", method="crypto", idempotency_key="key-0008"), ADMIN)
    assert e.value.status_code == 400


async def test_overview_lists_what_is_due_and_what_is_held(env):
    db = env
    a, _ = await finished(db, "9811111111", "Cool Air", 2000)
    ov = await VM.payouts_overview(ADMIN)
    row = next(r for r in ov["vendors"] if r["vendor_id"] == a["id"])
    assert row["due_inr"] == 2000.0 and row["due_jobs"] == 1 and ov["total_due_inr"] == 2000.0
    d = await VM.payouts_for_vendor(a["id"], ADMIN)
    assert d["csv"].startswith("booking,job,amount_inr") and "2000.00" in d["csv"]


# ------------------------------------------------------------------ SLA report
async def test_vendor_scorecard_numbers(env):
    db = env
    v = (await finished(db))[0]
    await db.vendor_leads.delete_many({})
    now = datetime.now(UTC)
    t0 = now - timedelta(days=3)

    def lead(i, **kw):
        return {"id": f"L{i}", "request_id": f"R{i}", "vendor_id": v["id"], "status": "quoted", "created_at": iso(t0), "quote": None, "updates": [], **kw}
    q = lambda h: {"amount_inr": 1000, "at": iso(t0 + timedelta(hours=h))}  # noqa: E731
    pay = {"amount": 1150, "quote_inr": 1000, "paid_at": iso(t0 + timedelta(hours=5))}
    sched = {"end_at": iso(t0 + timedelta(days=1, hours=2))}
    await db.vendor_leads.insert_many([
        lead(1, quote=q(2), payment=pay, status="confirmed", done_at=iso(t0 + timedelta(days=1, hours=4)), schedule=sched, started_at=iso(t0 + timedelta(days=1, hours=1)), feedback={"rating": 5}),
        lead(2, quote=q(1), payment=pay, status="vendor_cancelled"),
        lead(3, quote=q(3)),
        lead(4, status="open"),
        lead(5, quote=q(9), payment=pay, status="confirmed", done_at=iso(t0 + timedelta(days=1, hours=4)), schedule=sched, started_at=iso(t0 + timedelta(days=1, hours=5)), redo_count=1)])
    r = (await RP.build(30, now))["vendors"][0]
    assert r["requests"] == 5 and r["quoted"] == 4 and r["quote_rate"] == 80
    assert r["median_quote_hours"] == 2.5                                              # quotes after 2, 1, 3 and 9 hours
    assert r["booked"] == 3 and r["win_rate"] == 75 and r["jobs_done"] == 2
    assert r["completion_rate"] == 67 and r["vendor_cancelled"] == 1                   # 2 done, 1 dropped
    assert r["on_time_rate"] == 50 and r["redo_rate"] == 50 and r["avg_rating"] == 5.0
    assert any("Completion 67%" in w for w in r["watch"]) and any("Re-dos" in w for w in r["watch"])


async def test_rates_are_empty_not_zero_when_there_is_nothing_to_measure(env):
    db = env
    v, lid = await quoted(db, "9811111111", "Cool Air", 2000)
    r = (await RP.build(30))["vendors"][0]
    assert r["completion_rate"] is None and r["on_time_rate"] is None and r["redo_rate"] is None and r["avg_rating"] is None and r["watch"] == []


async def test_partner_and_agent_numbers(env):
    db = env
    now = datetime.now(UTC)
    d = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    date = d.date().isoformat()
    slot_dt = VO.slot_start(date, "10:00")
    await db.users.insert_one({"id": "p1", "name": "Ravi Kumar", "role": "partner", "partner": {"type": "human", "engagement": "full_time"}})
    base = {"user_id": "cust", "date": date, "slot": "10:00", "assigned_to": "p1", "status": "completed", "duration_mins": 30}
    await db.bookings.insert_many([
        {**base, "id": "b1", "started_at": iso(slot_dt + timedelta(minutes=5)), "partner_ack": {"status": "accepted", "asked_at": iso(now - timedelta(minutes=50)), "at": iso(now - timedelta(minutes=20))}},
        {**base, "id": "b2", "started_at": iso(slot_dt + timedelta(minutes=40)), "palerts": {"late_escalate": "x", "no_show_flag": "x"}, "declined_by": ["p1"]}])
    p = (await RP.build(30, now))["partners"][0]
    assert p["jobs"] == 2 and p["on_time_rate"] == 50 and p["median_acceptance_minutes"] == 30 and p["declined"] == 1 and p["no_show_flags"] == 1
    assert any("On time 50%" in w for w in p["watch"])
    t = iso(now - timedelta(hours=1))
    await db.agent_drafts.insert_many([
        {"id": "d1", "skill": "recommend", "status": "executed", "decided_by": "Ops", "created_at": iso(now - timedelta(minutes=40)), "decided_at": iso(now - timedelta(minutes=30))},
        {"id": "d2", "skill": "request_quotes", "status": "executed", "decided_by": "Tez (auto)", "created_at": t, "decided_at": t},
        {"id": "d3", "skill": "request_quotes", "status": "rejected", "decided_by": "Ops", "created_at": iso(now - timedelta(minutes=50)), "decided_at": iso(now - timedelta(minutes=20))},
        {"id": "d4", "skill": "recommend", "status": "stale", "created_at": t}])
    a = (await RP.build(30, now))["agent"]
    assert a["drafts"] == 4 and a["automatic"] == 1 and a["approved_by_people"] == 1 and a["rejected"] == 1 and a["stale"] == 1
    assert a["approval_rate"] == 50 and a["median_minutes_to_decide"] == 20 and a["by_skill"]["recommend"] == 2


async def test_report_only_covers_the_chosen_window(env):
    db = env
    v = await __import__("tests.test_vendors", fromlist=["make_vendor"]).make_vendor(db)
    await db.vendor_leads.insert_one({"id": "old", "request_id": "R", "vendor_id": v["id"], "status": "quoted", "created_at": iso(datetime.now(UTC) - timedelta(days=90)), "quote": None})
    assert (await RP.build(30))["vendors"] == [] and len((await RP.build(120))["vendors"]) == 1


async def test_a_job_paid_a_moment_ago_by_someone_else_is_not_paid_again(env, monkeypatch):
    """The ledger was read, then another admin paid the job before this click got to claim it."""
    db = env
    v, lid = await finished(db)
    stale = await VM.ledger(v["id"])
    assert stale["jobs"][0]["state"] == "due"
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"payout": {"id": "other-payout", "amount_inr": 2000.0, "at": "2026-12-02T10:00:00Z"}}})

    async def old_ledger(*a, **k):
        return stale
    monkeypatch.setattr(VM, "ledger", old_ledger)
    with pytest.raises(HTTPException) as e:
        await VM.mark_paid(VM.PayoutIn(vendor_id=v["id"], reference="UTR1", method="upi", idempotency_key="key-0009"), ADMIN)
    assert e.value.status_code == 409 and await db.vendor_payouts.count_documents({}) == 0
    assert (await db.vendor_leads.find_one({"id": lid}))["payout"]["id"] == "other-payout"
