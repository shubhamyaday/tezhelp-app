"""Full-time partner salary: entered monthly on the partner account, converted to a per-day rate, and recorded as a recurring Salaries expense (no GST, optional TDS)."""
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

import agent_cost as AC
import core
import crew as CR
import finance as F
import partner_pay as PP
import partner_salary as PS
import partners as PT
import revenue as R
import vendor_money as M
import vendors as V

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "adm", "name": "Ops", "role": "admin"}


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, PT, PS, F, AC, CR, PP, R, M, V):
        m.db = d
    await d.users.insert_one({"id": "adm", "name": "Ops", "role": "admin", "status": "active", "mobile": "+919999999999"})
    return d


def body(mobile="9811111111", **kw):
    base = dict(name="Ravi Kumar", mobile=mobile, pin="1234", categories=["Bathroom"], engagement="full_time", salary_monthly=52000)
    return PT.PartnerIn(**{**base, **kw})


async def exps(d):
    return await d.expenses.find({"auto": "partner_salary"}).to_list(20)


async def month_rows(month=None):
    return [r for r in (await F.list_expenses(month, ADMIN))["rows"] if r.get("auto")]


async def test_full_time_needs_a_salary_and_gets_per_day_rate_and_expense(d):
    with pytest.raises(HTTPException) as e:
        await PT.create_partner(body(salary_monthly=0), ADMIN)
    assert e.value.status_code == 400
    c = await PT.create_partner(body(), ADMIN)
    s = c["salary"]
    assert s["monthly"] == 52000 and s["working_days"] == 26 and s["off_days"] == 4 and s["per_day"] == 2000.0 and s["tds_pct"] == 0
    [x] = await exps(d)
    assert x["category"] == "salaries" and x["amount"] == 52000 and x["gst_rate"] == 0 and x["itc"] is False and x["repeat"] == "monthly" and x["partner_id"] == c["id"]
    rows = await month_rows()
    assert len(rows) == 1 and rows[0]["amount"] == 52000 and rows[0]["gst"] == 0 and rows[0]["total"] == 52000


async def test_working_days_change_the_per_day_rate_and_tds_is_withheld_not_added(d):
    c = await PT.create_partner(body(working_days=24, tds_pct=10), ADMIN)
    s = c["salary"]
    assert s["per_day"] == 2166.67 and s["tds_monthly"] == 5200 and s["net_monthly"] == 46800
    [x] = await exps(d)
    assert x["amount"] == 52000 and x["tds_pct"] == 10 and x["tds_amount"] == 5200          # cost to TezHelp stays the gross salary
    assert "TDS 10%" in x["note"]


async def test_salary_expense_cannot_be_edited_or_deleted_from_expenses(d):
    await PT.create_partner(body(), ADMIN)
    [x] = await exps(d)
    with pytest.raises(HTTPException) as e:
        await F.delete_expense(x["id"], ADMIN)
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:
        await F.edit_expense(x["id"], F.ExpenseIn(date=x["date"], category="salaries", description="x y", amount=1), ADMIN)
    assert e.value.status_code == 409


async def test_salary_revision_applies_from_next_month_and_never_rewrites_history(d):
    c = await PT.create_partner(body(), ADMIN)
    await PT.update_partner(c["id"], body(salary_monthly=60000, name="Ravi K"), ADMIN)
    old, new = sorted(await exps(d), key=lambda x: x["date"])
    assert old["amount"] == 52000 and old["end_date"] and new["amount"] == 60000 and new["end_date"] is None and new["date"] > old["end_date"]
    this_month = await month_rows()
    assert [r["amount"] for r in this_month] == [52000]                                      # this month stays at the old salary
    nxt = (core.today_ist().replace(day=28) + timedelta(days=5)).strftime("%Y-%m")
    assert [r["amount"] for r in await month_rows(nxt)] == [60000]


async def test_inactive_stops_salary_and_coming_back_in_the_same_month_does_not_double_count(d):
    c = await PT.create_partner(body(), ADMIN)
    await PT.update_partner(c["id"], body(active=False), ADMIN)
    [x] = await exps(d)
    assert x["end_date"] == core.today_ist().isoformat()
    await PT.update_partner(c["id"], body(active=True), ADMIN)
    [x] = await exps(d)                                                                       # reopened, not duplicated
    assert x["end_date"] is None and len(await month_rows()) == 1


async def test_ban_stops_the_salary(d):
    c = await PT.create_partner(body(), ADMIN)
    await CR.ban_partner(c["id"], CR.BanIn(reason="Left without notice"), ADMIN)
    [x] = await exps(d)
    assert x["end_date"] == core.today_ist().isoformat()


async def test_part_time_has_no_salary_and_switching_to_it_stops_the_expense(d):
    c = await PT.create_partner(body(), ADMIN)
    r = await PT.update_partner(c["id"], body(engagement="part_time", salary_monthly=0, pay_per_job=300), ADMIN)
    assert not r["salary"]
    [x] = await exps(d)
    assert x["end_date"] == core.today_ist().isoformat()
    p = await PT.create_partner(body("9822222222", name="Meena Das", engagement="part_time", salary_monthly=0, pay_per_job=300), ADMIN)
    assert not p["salary"] and len(await exps(d)) == 1


async def test_existing_full_time_partner_without_salary_can_still_be_edited_but_a_set_salary_cannot_be_blanked(d):
    legacy = {"id": "old", "name": "Old Hand", "mobile": "+919833333333", "role": "partner", "status": "active", "created_at": "2026-01-01T00:00:00Z",
              "partner": {"type": "human", "engagement": "full_time", "categories": [], "weekly": {}, "leave_dates": [], "online": True}}
    await d.users.insert_one(legacy)
    await PT.update_partner("old", body("9833333333", name="Old Hand", salary_monthly=0), ADMIN)      # no salary recorded yet: allowed
    assert not await exps(d)
    await PT.update_partner("old", body("9833333333", name="Old Hand", salary_monthly=30000), ADMIN)
    assert len(await exps(d)) == 1
    with pytest.raises(HTTPException) as e:
        await PT.update_partner("old", body("9833333333", name="Old Hand", salary_monthly=0), ADMIN)
    assert e.value.status_code == 400


# ---------------------------------------------------------------- per-day performance
async def _job(d, pid, day, subtotal, status="completed", paid="paid", mins=60, pay=None):
    import uuid
    await d.bookings.insert_one({"id": uuid.uuid4().hex, "assigned_to": pid, "date": day, "status": status, "payment_status": paid, "subtotal": subtotal,
                                 "duration_mins": mins, **({"partner_pay": {"amount": pay}} if pay is not None else {})})


async def test_performance_sets_jobs_and_revenue_against_the_per_day_salary(d):
    c = await PT.create_partner(body(), ADMIN)                       # 52000 / 26 = 2000 a day
    t = core.today_ist()
    m = t.strftime("%Y-%m")
    first = t.replace(day=1)
    await _job(d, c["id"], first.isoformat(), 1500)
    await _job(d, c["id"], first.isoformat(), 1800, mins=90)
    await _job(d, c["id"], first.isoformat(), 999, status="cancelled")      # not done: ignored
    await _job(d, c["id"], first.isoformat(), 700, paid="pending")          # done but not paid: a job, no revenue
    r = await PS.performance(c["id"], m, ADMIN)
    day = r["days"][0]
    assert day["jobs"] == 3 and day["revenue"] == 3300 and day["hours"] == 3.5
    if day["working"]:
        assert day["cost"] == 2000 and day["net"] == 1300
    tot = r["totals"]
    assert tot["jobs"] == 3 and tot["revenue"] == 3300
    assert tot["cost"] == round(2000 * tot["working_days"], 2) or tot["cost"] == 52000
    assert tot["cost"] <= 52000
    assert tot["revenue_per_job"] == 1100 and r["salary"]["per_day"] == 2000.0


async def test_performance_cost_never_passes_the_monthly_salary_and_skips_future_and_leave(d):
    c = await PT.create_partner(body(working_days=1), ADMIN)         # 52000 a day, so one day eats the whole month
    t = core.today_ist()
    r = await PS.performance(c["id"], t.strftime("%Y-%m"), ADMIN)
    assert r["totals"]["cost"] <= 52000
    assert all(x["date"] <= t.isoformat() for x in r["days"])
    if len(r["days"]) > 3:
        await d.users.update_one({"id": c["id"]}, {"$set": {"partner.leave_dates": [r["days"][1]["date"]]}})
        r2 = await PS.performance(c["id"], t.strftime("%Y-%m"), ADMIN)
        assert r2["days"][1]["leave"] is True and r2["days"][1]["working"] is False and r2["days"][1]["cost"] == 0


async def test_performance_part_time_cost_is_the_pay_on_their_jobs_and_vendor_crew_is_refused(d):
    c = await PT.create_partner(body(mobile="9822222222", engagement="part_time", salary_monthly=0, pay_per_job=300), ADMIN)
    t = core.today_ist()
    await _job(d, c["id"], t.isoformat(), 1000, pay=600)
    r = await PS.performance(c["id"], t.strftime("%Y-%m"), ADMIN)
    assert r["salary"] is None and r["totals"]["cost"] == 600 and r["totals"]["net"] == 400
    await d.users.insert_one({"id": "crew1", "name": "Crew", "role": "partner", "partner": {"type": "vendor"}})
    with pytest.raises(HTTPException) as e:
        await PS.performance("crew1", None, ADMIN)
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        await PS.performance(c["id"], "nonsense", ADMIN)
    assert e.value.status_code == 400


async def test_performance_a_past_month_and_a_future_month(d):
    c = await PT.create_partner(body(), ADMIN)
    await _job(d, c["id"], "2026-01-05", 2500)
    r = await PS.performance(c["id"], "2026-01", ADMIN)
    assert len(r["days"]) == 31 and r["totals"]["jobs"] == 1 and r["totals"]["revenue"] == 2500
    nxt = (core.today_ist().replace(day=28) + timedelta(days=10)).strftime("%Y-%m")
    f = await PS.performance(c["id"], nxt, ADMIN)
    assert f["days"] == [] and f["totals"]["jobs"] == 0 and f["totals"]["cost"] == 0
