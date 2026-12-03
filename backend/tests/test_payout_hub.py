"""One payouts hub for vendors and part-time partners: start (processing) -> paid or failed, hold, and what each payee sees."""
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
import partner_pay as PP
import payout_hub as H
import vendor_money as VM
import vendors as V

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
VENDOR = {"id": "v1", "name": "Sharma", "role": "partner", "status": "active", "mobile": "1", "partner": {"type": "vendor", "vendor": {"business_name": "Sharma Services"}}}


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, H, VM, PP, V):
        m.db = d
    old = V._iso(datetime.now(timezone.utc) - timedelta(days=3))
    await d.users.insert_many([VENDOR, {"id": "h1", "name": "Ravi", "role": "partner", "status": "active", "mobile": "2", "partner": {"type": "human", "engagement": "part_time", "pay": {"per_job": 300}}}])
    await d.te_requests.insert_one({"_id": "r1", "category": "plumbing", "description": "Leak"})
    await d.vendor_leads.insert_one({"id": "l1", "request_id": "r1", "vendor_id": "v1", "status": "confirmed", "booking_code": "VS1", "done_at": old, "payment": {"amount": 1100.0, "quote_inr": 1000.0, "paid_at": old}})
    await d.bookings.insert_one({"id": "b1", "code": "TZ1", "service_name": "Clean", "date": "2026-12-01", "partner_pay": {"amount": 300, "partner_id": "h1", "paid": False}})
    return d


async def test_hub_lists_both_kinds_with_due(d):
    h = await H.hub(ADMIN)
    by = {r["kind"]: r for r in h["payees"]}
    assert by["vendor"]["due"] == 1000 and by["partner"]["due"] == 300 and h["totals"]["vendor_due"] == 1000 and h["totals"]["partner_due"] == 300
    assert by["vendor"]["status"] == "due"


async def test_vendor_processing_then_paid_updates_what_they_see(d):
    out = await VM.mark_paid(VM.PayoutIn(vendor_id="v1", method="upi", status="processing", idempotency_key="k" * 10), ADMIN)
    assert out["status"] == "processing" and out["paid_at"] is None
    e = await VM.my_earnings(VENDOR)
    assert e["processing_inr"] == 1000 and e["paid_inr"] == 0 and e["jobs"][0]["state"] == "processing" and e["payouts"][0]["status"] == "processing"
    assert (await H.hub(ADMIN))["payees"][0]["status"] == "processing"
    await H.mark_paid("vendor", out["id"], H.PaidIn(reference="UTR9999"), ADMIN)
    e = await VM.my_earnings(VENDOR)
    assert e["paid_inr"] == 1000 and e["processing_inr"] == 0 and e["payouts"][0]["reference"] == "UTR9999"
    with pytest.raises(HTTPException):
        await H.mark_paid("vendor", out["id"], H.PaidIn(reference="UTR9999"), ADMIN)


async def test_failed_payout_returns_money_to_due_for_both_kinds(d):
    v = await VM.mark_paid(VM.PayoutIn(vendor_id="v1", method="bank", status="processing", idempotency_key="k" * 10), ADMIN)
    await H.mark_failed("vendor", v["id"], H.FailIn(reason="Bank rejected the transfer"), ADMIN)
    assert (await VM.my_earnings(VENDOR))["due_inr"] == 1000
    p = await PP.pay_out("h1", PP.PayoutIn(method="upi", status="processing"), ADMIN)
    assert (await PP.my_earnings(await d.users.find_one({"id": "h1"})))["processing"] == 300
    await H.mark_failed("partner", p["payout_id"], H.FailIn(reason="Wrong UPI id"), ADMIN)
    r = await PP.my_earnings(await d.users.find_one({"id": "h1"}))
    assert r["due"] == 300 and r["processing"] == 0
    await PP.pay_out("h1", PP.PayoutIn(method="upi", reference="UTR1"), ADMIN)             # can be paid again straight after
    assert (await PP.my_earnings(await d.users.find_one({"id": "h1"})))["paid_total"] == 300


async def test_hold_blocks_payouts_and_is_visible_then_release(d):
    await H.hold("vendor", "v1", H.HoldIn(reason="GST invoice pending"), ADMIN)
    with pytest.raises(HTTPException) as e:
        await VM.mark_paid(VM.PayoutIn(vendor_id="v1", method="upi", reference="UTR1", idempotency_key="k" * 10), ADMIN)
    assert e.value.status_code == 409
    assert (await VM.my_earnings(await d.users.find_one({"id": "v1"})))["on_hold"] == "GST invoice pending"
    assert (await H.hub(ADMIN))["payees"][0]["status"] == "on_hold" or any(r["status"] == "on_hold" for r in (await H.hub(ADMIN))["payees"])
    await H.release("vendor", "v1", ADMIN)
    out = await VM.mark_paid(VM.PayoutIn(vendor_id="v1", method="upi", reference="UTR1", idempotency_key="k" * 10), ADMIN)
    assert out["status"] == "paid"


async def test_payee_notified_at_each_step_and_paid_needs_reference(d):
    with pytest.raises(HTTPException):
        await VM.mark_paid(VM.PayoutIn(vendor_id="v1", method="upi", idempotency_key="k" * 10), ADMIN)       # paid with no reference
    out = await VM.mark_paid(VM.PayoutIn(vendor_id="v1", method="upi", status="processing", idempotency_key="k" * 10), ADMIN)
    await H.mark_paid("vendor", out["id"], H.PaidIn(reference="UTR77"), ADMIN)
    titles = [n["title"] async for n in d.notifications.find({"user_id": "v1"})]
    assert "Payment being processed" in titles and "Payment sent" in titles


async def test_detail_shape_for_both(d):
    v = await H.detail("vendor", "v1", ADMIN)
    p = await H.detail("partner", "h1", ADMIN)
    assert v["due"] == 1000 and v["jobs"][0]["state"] == "due" and p["due"] == 300 and p["jobs"][0]["amount"] == 300
    with pytest.raises(HTTPException):
        await H.detail("partner", "v1", ADMIN)
