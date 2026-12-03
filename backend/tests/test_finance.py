from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from datetime import date, datetime, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import agent_cost as AC
import core
import finance as F
import partner_pay as PP
import revenue as R
import vendor_money as M
import vendors as V

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}


def today_iso(h=5):
    t = core.today_ist()
    return datetime(t.year, t.month, t.day, h, 0, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, F, R, M, V, PP, AC):
        m.db = d
    NOW = today_iso()
    await d.plans.insert_one({"id": "p1", "name": "Home Care", "gst_rate": 18})
    await d.users.insert_many([{"id": "c1", "name": "Asha", "role": "customer", "created_at": NOW},
                               {"id": "v1", "name": "Sharma", "role": "partner", "status": "active", "partner": {"type": "vendor", "vendor": {"business_name": "Sharma Services"}}},
                               {"id": "h1", "name": "Ravi", "role": "partner", "status": "active", "mobile": "1", "partner": {"type": "human", "engagement": "part_time", "weekly": {str(i): {"on": True, "start": "09:00", "end": "17:00"} for i in range(7)}}}])
    await d.orders.insert_one({"id": "o1", "status": "PAID", "kind": "membership", "amount": 1180.0, "paid_at": NOW, "created_at": NOW, "user_id": "c1", "intent": {"plan_id": "p1"}})
    await d.bookings.insert_one({"id": "b1", "code": "TZ1", "service_name": "Clean", "status": "completed", "payment_status": "paid", "created_at": NOW, "date": core.today_ist().isoformat(), "user_id": "c1", "assigned_to": "h1", "assigned_name": "Ravi", "duration_mins": 120,
                                 "subtotal": 500.0, "gst": 90.0, "total": 590.0, "partner_pay": {"amount": 100, "partner_id": "h1", "paid": False}, "lines": []})
    await d.te_requests.insert_one({"_id": "r1", "customer_id": "c1", "category": "plumbing"})
    await d.vendor_leads.insert_one({"id": "l1", "request_id": "r1", "vendor_id": "v1", "status": "confirmed", "booking_code": "VS1", "payment": {"amount": 1100.0, "quote_inr": 1000.0, "paid_at": NOW}})
    return d


def exp(**kw):
    base = dict(date=core.today_ist().isoformat(), category="tech", description="Server", amount=1000, gst_rate=18)
    return F.ExpenseIn(**{**base, **kw})


async def test_expense_crud_and_monthly_recurrence(d):
    e = await F.add_expense(exp(repeat="monthly", date=core.today_ist().replace(day=1).isoformat()), ADMIN)
    await F.add_expense(exp(description="Ads", category="marketing", amount=500, gst_rate=0), ADMIN)
    r = await F.list_expenses(None, ADMIN)
    assert r["excl_gst"] == 1500 and r["gst"] == 180 and r["total"] == 1680 and {c["category"] for c in r["by_category"]} == {"tech", "marketing"}
    nxt = core.today_ist().replace(day=28) .replace(day=1)
    await F.edit_expense(e["id"], exp(repeat="monthly", date=core.today_ist().replace(day=1).isoformat(), amount=2000), ADMIN)
    assert (await F.list_expenses(None, ADMIN))["excl_gst"] == 2500
    await F.delete_expense(e["id"], ADMIN)
    assert (await F.list_expenses(None, ADMIN))["excl_gst"] == 500
    with pytest.raises(HTTPException):
        await F.delete_expense(e["id"], ADMIN)
    with pytest.raises(HTTPException):
        await F.add_expense(exp(category="nonsense"), ADMIN)


async def test_recurring_occurrences_clamp_month_end_and_respect_end_date():
    e = {"date": "2026-01-31", "repeat": "monthly", "end_date": "2026-04-30"}
    assert [d.isoformat() for d in F._occurrences(e, date(2026, 1, 1), date(2026, 12, 31))] == ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"]
    assert F._occurrences({"date": "2026-03-10", "repeat": "none"}, date(2026, 3, 1), date(2026, 3, 9)) == []


async def test_overview_ties_revenue_costs_gst_and_profit(d):
    await F.add_expense(exp(amount=200, gst_rate=18), ADMIN)
    o = await F.overview("month", ADMIN)
    assert o["revenue"]["gross"] == 1180 + 590 + 1100 and o["revenue"]["by_source"]["membership"]["net"] == 1000
    assert o["costs"]["vendor_payout_accrued"] == 1000 and o["costs"]["partner_pay_accrued"] == 100 and o["costs"]["operating"] == 200
    net = o["revenue"]["net"]
    assert o["profit"]["gross_profit"] == round(net - 1100, 2) and o["profit"]["operating_profit"] == round(net - 1100 - 200, 2)
    assert o["gst"]["input_credit"] == 36 and o["gst"]["net_payable"] == round(o["gst"]["collected"] - 36, 2)
    k = o["kpis"]
    assert k["orders"] == 2 and k["aov"] == round((590 + 1100) / 2, 2)
    assert o["membership"]["active"] == 0 and o["utilization"]["partners"][0]["booked_hours"] == 2.0


async def test_payouts_due_and_paid_and_cash(d):
    await d.partner_payouts.insert_one({"id": "pp1", "partner_id": "h1", "amount": 300.0, "paid_at": today_iso()})
    await d.vendor_payouts.insert_one({"id": "vp1", "vendor_id": "v1", "amount_inr": 800.0, "paid_at": today_iso()})
    await F.save_settings(F.FinSettingsIn(cash_balance=50000, monthly_revenue_target=100000), ADMIN)
    o = await F.overview("today", ADMIN)
    assert o["payouts"]["vendor_paid"] == 800 and o["payouts"]["partner_paid"] == 300 and o["payouts"]["partner_due_now"] == 100
    assert o["cash"]["out"] == 1100 and o["cash"]["balance"] == 50000 and o["projection"]["target"] == 100000


async def test_projection_uses_recurring_expenses_for_the_whole_month(d):
    await F.add_expense(exp(description="Rent", category="rent", amount=30000, gst_rate=0, repeat="monthly", date=core.today_ist().replace(day=1).isoformat()), ADMIN)
    o = await F.overview("month", ADMIN)
    p = o["projection"]
    assert p["operating_expenses"] == 30000 and p["recurring_costs_monthly"] == 30000
    assert p["net_revenue"] >= p["mtd_net"] and p["operating_profit"] == round(p["net_revenue"] - p["variable_costs"] - 30000, 2)
    assert p["breakeven_net_revenue"] and len(o["daily"]) == core.today_ist().day
