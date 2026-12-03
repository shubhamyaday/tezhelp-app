from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core
import revenue as R
import vendor_money as M
import vendors as V

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "a1", "role": "admin"}
NOW = "2026-12-03T05:00:00Z"


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, R, M, V):
        m.db = d
    await d.plans.insert_one({"id": "p1", "name": "Home Care", "gst_rate": 18})
    await d.users.insert_many([{"id": "c1", "name": "Asha", "role": "customer"}, {"id": "v1", "name": "Sharma", "role": "partner", "partner": {"type": "vendor", "vendor": {"business_name": "Sharma Services"}}}])
    await d.orders.insert_one({"id": "o1", "status": "PAID", "kind": "membership", "amount": 1180.0, "paid_at": NOW, "created_at": NOW, "user_id": "c1", "intent": {"plan_id": "p1"}})
    await d.orders.insert_one({"id": "o2", "status": "PAID", "kind": "booking", "amount": 999.0, "paid_at": NOW, "created_at": NOW, "user_id": "c1"})    # counted through the booking, not here
    await d.bookings.insert_one({"id": "b1", "code": "TZ1", "service_name": "Bathroom clean", "status": "completed", "payment_status": "paid", "created_at": NOW, "user_id": "c1", "customer_name": "Asha", "assigned_name": "Ravi",
                                 "subtotal": 549.0, "gst": 98.82, "total": 647.82, "extras_total": 0,
                                 "lines": [{"kind": "service", "name": "Bathroom clean", "qty": 1, "amount": 500, "gst": 90}, {"kind": "platform_fee", "name": "Platform fee", "qty": 1, "amount": 49, "gst": 8.82}]})
    await d.te_requests.insert_one({"_id": "r1", "customer_id": "c1", "category": "plumbing"})
    await d.vendor_leads.insert_one({"id": "l1", "request_id": "r1", "vendor_id": "v1", "status": "confirmed", "booking_code": "VS1", "payment": {"amount": 1100.0, "quote_inr": 1000.0, "paid_at": NOW}, "extras_paid_inr": 220.0, "extras_vendor_inr": 200.0})
    return d


async def test_overview_splits_sources_and_does_not_double_count(d):
    o = await R.overview(month="2026-12", months=12, admin=ADMIN)
    s = o["sources"]
    assert s["membership"]["gross"] == 1180.0 and s["membership"]["net"] == 1000.0 and s["membership"]["gst"] == 180.0
    assert s["visit"]["gross"] == 647.82 and s["visit"]["platform_fees"] == 49.0 and s["visit"]["net"] == 549.0
    v = s["vendor"]
    assert v["gross"] == 1320.0 and v["partner_cost"] == 1200.0           # quote 1000 + extra 200 paid out
    assert o["summary"]["gross"] == 1180 + 647.82 + 1320 and o["summary"]["count"] == 3


async def test_vendor_row_shows_margin_and_assumed_gst(d):
    o = await R.overview(month="2026-12", months=12, admin=ADMIN)
    row = next(x for x in o["jobs"] if x["source"] == "vendor")
    assert row["partner"] == "Sharma Services" and row["customer_name"] == "Asha"
    names = [b["name"] for b in row["breakup"]]
    assert "Extra work paid" in names and any(n.startswith("TezHelp margin") for n in names) and any("assumed" in n for n in names)
    assert row["tez_net"] == round(120 / 1.18, 2)


async def test_trend_lists_each_month_with_source_totals(d):
    o = await R.overview(months=3, admin=ADMIN)
    assert len(o["trend"]) == 3 and o["trend"][-1]["month"] == o["months"][0]
