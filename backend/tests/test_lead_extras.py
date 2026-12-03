"""Extra work on vendor jobs: quoted on site, compared by Tez, approved and paid by the customer, vendor payout grows."""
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
import lead_extras as X
import vendor_money as M
import vendors as V

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
VENDOR = {"id": "v1", "name": "Sharma", "role": "partner", "partner": {"type": "vendor"}}
CREW = {"id": "k1", "name": "Mohan", "role": "partner", "partner": {"type": "crew", "vendor_id": "v1"}}
CUST = {"id": "c1", "name": "Cust", "role": "customer"}


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = X.db = V.db = M.db = d
    await d.users.insert_many([{**VENDOR, "status": "active", "mobile": "1", "partner": {"type": "vendor", "vendor": {"commission_pct": 10}}}, {**ADMIN, "status": "active", "mobile": "2"}])
    await d.te_requests.insert_one({"_id": "r1", "customer_id": "c1", "category": "plumbing", "status": "in_progress"})
    await d.vendor_leads.insert_one({"id": "l1", "request_id": "r1", "vendor_id": "v1", "crew_id": "k1", "status": "started", "payment": {"quote_inr": 1000, "amount": 1100, "paid_at": "x"}})
    return d


async def test_fair_extra_goes_to_customer_with_margin_and_comparison(d):
    x = await X.submit("l1", X.LeadExtraIn(title="New tap", amount_inr=200), CREW)
    assert x["status"] == "pending_customer" and x["customer_price_inr"] == 220 and x["comparison"]["verdict"] == "fair" and x["comparison"]["original_inr"] == 1000


async def test_big_jump_goes_to_admin_first_then_customer(d):
    x = await X.submit("l1", X.LeadExtraIn(title="Replace pipeline", amount_inr=900), VENDOR)
    assert x["status"] == "pending_admin" and await X.customer_list("l1", CUST) == []
    await X.decide(x["id"], X.DecisionIn(approve=True), ADMIN)
    assert (await X.customer_list("l1", CUST))[0]["status"] == "pending_customer"


async def test_only_the_jobs_own_people_can_submit_and_job_must_be_started(d):
    with pytest.raises(HTTPException) as e:
        await X.submit("l1", X.LeadExtraIn(title="Sneaky extra", amount_inr=100), {**CREW, "id": "other"})
    assert e.value.status_code == 404
    await d.vendor_leads.update_one({"id": "l1"}, {"$set": {"status": "won"}})
    with pytest.raises(HTTPException) as e:
        await X.submit("l1", X.LeadExtraIn(title="Too early", amount_inr=100), CREW)
    assert e.value.status_code == 409


async def test_payment_is_idempotent_and_raises_vendor_payout(d):
    x = await X.submit("l1", X.LeadExtraIn(title="New tap", amount_inr=200), CREW)
    order = {"ref_id": x["id"], "user_id": "c1", "amount": 220.0}
    await X.apply_lead_extra_order(order)
    await X.apply_lead_extra_order(order)
    l = await d.vendor_leads.find_one({"id": "l1"})
    assert l["extras_vendor_inr"] == 200 and l["extras_paid_inr"] == 220
    assert M.payable_inr(l) == 1200 * 1.0 - 0 or M.payable_inr(l) == 1200.0


async def test_decline_and_other_customer_blocked(d):
    x = await X.submit("l1", X.LeadExtraIn(title="New tap", amount_inr=200), CREW)
    with pytest.raises(HTTPException) as e:
        await X.decline("l1", x["id"], X.DeclineIn(), {"id": "zz", "role": "customer"})
    assert e.value.status_code == 404
    await X.decline("l1", x["id"], X.DeclineIn(reason="no"), CUST)
    assert (await d.lead_extras.find_one({"id": x["id"]}))["status"] == "declined"


async def test_vendor_cannot_finish_while_extra_pending(d):
    await X.submit("l1", X.LeadExtraIn(title="New tap", amount_inr=200), CREW)
    with pytest.raises(HTTPException) as e:
        await V.post_update("l1", V.UpdateIn(text="all done", done=True), VENDOR)
    assert e.value.status_code == 400


async def test_refund_extra_takes_back_vendor_share_and_adjusts_if_paid_out(d):
    import vendor_ops as O
    x = await X.submit("l1", X.LeadExtraIn(title="New tap", amount_inr=200), CREW)
    await d.orders.insert_one({"id": "o1", "status": "PAID", "razorpay_payment_id": "pay_1", "amount": 220.0})
    await d.lead_extras.update_one({"id": x["id"]}, {"$set": {"order_id": "o1"}})
    await X.apply_lead_extra_order({"ref_id": x["id"], "user_id": "c1", "amount": 220.0})
    calls = []

    async def fake(pid, paise, receipt):
        calls.append((pid, paise))
        return {"id": "rf_1"}
    O.refund_fn = fake
    await d.vendor_leads.update_one({"id": "l1"}, {"$set": {"payout": {"id": "p1"}}})
    await X.refund_extra(x["id"], X.RefundIn(reason="Customer unhappy"), ADMIN)
    assert calls == [("pay_1", 22000)]
    assert (await d.lead_extras.find_one({"id": x["id"]}))["status"] == "refunded" and (await d.vendor_leads.find_one({"id": "l1"}))["extras_vendor_inr"] == 0
    assert (await d.vendor_adjustments.find_one({"kind": "extra_refund"}))["amount_inr"] == -200
    with pytest.raises(HTTPException):
        await X.refund_extra(x["id"], X.RefundIn(reason="Again again"), ADMIN)


async def test_ai_note_is_optional_and_never_blocks(d, monkeypatch):
    import llm
    x = await X.submit("l1", X.LeadExtraIn(title="New tap", amount_inr=200), CREW)
    assert x["comparison"]["ai_note"] is None          # no API key in tests
    async def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr("asyncio.wait_for", boom)
    assert await llm.note("s", "f") is None
