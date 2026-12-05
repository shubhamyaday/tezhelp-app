"""The itemised breakup on every payment screen: list price, each named discount, GST by rate, total. The parts must add up to what is charged."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core
core.FREE_ADDON_CREDITS = True   # these tests cover the credit mechanism itself
import home_plan as HP
import membership_engine as ME
import price_breakup as PB
from core import line, totals

pytestmark = pytest.mark.asyncio


def adds_up(b: dict):
    assert b["balanced"], b
    assert round(b["list_total"] - b["discount_total"], 2) == b["taxable"]
    assert round(sum(d["amount"] for d in b["discounts"]), 2) == b["discount_total"]
    assert round(b["taxable"] + b["gst_total"], 2) == b["total"]
    assert round(sum(g["amount"] for g in b["gst"]), 2) == b["gst_total"]


# ------------------------------------------------------------------ bookings
def test_non_member_pays_list_price_plus_platform_fee_and_gst():
    lines = [line("Bathroom Care · 2 bathroom(s)", 600, 2, 18, "service", False, "s1", 600), line("Platform fee", 49, 1, 18, "platform_fee", False, "pf", 49)]
    q = totals(lines)
    b = PB.booking_breakup(lines, q["total"])
    adds_up(b)
    assert b["discounts"] == [] and b["discount_total"] == 0
    assert [i["amount"] for i in b["items"]] == [1200, 49] and b["items"][0]["detail"] == "2 × ₹600"
    assert b["gst"] == [{"rate": 18.0, "on": 1249.0, "amount": 224.82}] and b["total"] == 1473.82
    assert "Members don't pay the platform fee." in b["notes"]


def test_member_price_is_shown_as_a_named_discount_off_the_list_price():
    lines = [line("Bathroom Care · 2 bathroom(s)", 500, 2, 18, "service", False, "s1", 600)]    # member rate 500 against 600
    q = totals(lines)
    b = PB.booking_breakup(lines, q["total"])
    adds_up(b)
    assert b["list_total"] == 1200 and b["taxable"] == 1000
    assert [(d["label"], d["amount"]) for d in b["discounts"]] == [("Member price (16.7% off)", 200.0)]
    assert b["total"] == 1180.0


def test_covered_visit_and_free_addon_credit_are_each_a_discount_and_extra_units_are_charged():
    lines = [line("Bathroom Care · 1 bathroom(s)", 500, 1, 18, "service", True, "s1", 600),
             line("Extra bathroom(s) beyond membership", 500, 1, 18, "extra_units", False, "s1", 600),
             line("Descaling (free with your plan)", 250, 1, 18, "addon", True, "a1", 250),
             line("Mirror polish", 100, 2, 18, "addon", False, "a2", 100)]
    q = totals(lines)
    b = PB.booking_breakup(lines, q["total"])
    adds_up(b)
    got = {d["key"]: d["amount"] for d in b["discounts"]}
    assert got == {"covered": 600.0, "free_addon": 250.0, "member_price": 100.0}
    assert [i["name"] for i in b["items"]][2] == "Descaling"            # the "(free with your plan)" tag moves into the discount line
    assert b["taxable"] == 700.0 and b["total"] == 826.0                  # 500 extra bathroom + 200 mirror polish, plus 18%


def test_a_fully_covered_booking_shows_zero_to_pay_and_still_balances():
    lines = [line("Bathroom Care · 1 bathroom(s)", 500, 1, 18, "service", True, "s1", 600)]
    q = totals(lines)
    b = PB.booking_breakup(lines, q["total"])
    adds_up(b)
    assert b["total"] == 0 and b["gst"] == [] and b["discount_total"] == 600


def test_mixed_gst_rates_are_grouped_by_rate():
    lines = [line("A", 100, 1, 18, "service", False, "a", 100), line("B", 100, 1, 5, "addon", False, "b", 100), line("C", 50, 2, 18, "addon", False, "c", 50)]
    q = totals(lines)
    b = PB.booking_breakup(lines, q["total"])
    adds_up(b)
    assert b["gst"] == [{"rate": 5.0, "on": 100.0, "amount": 5.0}, {"rate": 18.0, "on": 200.0, "amount": 36.0}]


# ------------------------------------------------------------------ memberships
@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = ME.db = HP.db = d
    await d.services.insert_one({"id": "bath", "name": "Bathroom Care", "price": 328, "unit_label": "bathroom", "active": True, "sort": 1, "gst_rate": 18})
    return d


async def custom(units, freq, months, billing="monthly"):
    return await ME.quote_membership(None, ME.ConfigIn(items=[ME.ItemIn(service_id="bath", units=units, frequency=freq)], commitment_months=months, billing=billing))


async def test_custom_membership_names_every_discount_and_they_add_up(db):
    await db.settings.update_one({"id": "global"}, {"$set": {"custom_membership": {"min_unit_price": 0}}}, upsert=True)
    q = await custom(3, "monthly", 3, "upfront")                    # member 10% + 3 month 5% + upfront 3% = 18%
    b = q["breakup"]
    adds_up(b)
    assert b["total"] == q["due_today"] and b["taxable"] == q["subtotal"] and b["gst_total"] == q["gst"]
    assert [d["label"] for d in b["discounts"]] == ["Member discount (10%)", "3-month commitment (5%)", "Paying upfront (3%)"]
    assert b["discount_total"] == q["discount"] and q["discount"] == pytest.approx(328 * 3 * 3 * 0.18, abs=0.02)
    assert b["notes"] == []


async def test_a_discount_limit_is_explained_not_hidden(db):
    q = await custom(1, "monthly", 6)                                # the 285 floor binds: 18% would break it, so it is cut back
    b = q["breakup"]
    adds_up(b)
    assert b["discounts"] and all("%" not in d["label"] for d in b["discounts"])
    assert any("limited to" in n for n in b["notes"])


async def test_fixed_plan_with_gst_inclusive_price_is_split_and_explained(db):
    await db.plans.insert_one({"id": "p99", "name": "Care 99", "price": 99, "price_includes_gst": True, "gst_rate": 18, "active": True,
                               "commitment_months": 1, "billing": "monthly", "items": [{"service_id": "bath", "units": 1, "visits_per_month": 1}]})
    q = await ME.quote_membership("p99", None)
    b = q["breakup"]
    adds_up(b)
    assert b["total"] == 99.0 and b["taxable"] == 83.9 and b["gst_total"] == 15.1 and b["discounts"] == []
    assert any("already includes GST" in n for n in b["notes"])


async def test_monthly_billing_states_the_later_payments(db):
    q = await custom(1, "monthly", 3)
    assert q["future_payments"] > 0
    assert any("every month" in n and "automatically" in n for n in q["breakup"]["notes"])


# ------------------------------------------------------------------ plan top-up
def test_topup_is_prorated_and_totals_exactly_what_is_charged():
    lines = [{"name": "Bathroom Care", "target_units": 3, "unit_label": "per bathroom", "frequency_label": "Every week", "monthly_extra_ex_gst": 1000.0, "list_monthly_ex_gst": 1000.0, "member_saving_ex_gst": 0.0, "frequency_saving_ex_gst": 0.0, "gst_rate": 18.0, "already_covered": False},
             {"name": "Kitchen", "target_units": 1, "unit_label": "kitchen", "frequency_label": "Monthly", "monthly_extra_ex_gst": 0.0, "list_monthly_ex_gst": 0.0, "member_saving_ex_gst": 0.0, "frequency_saving_ex_gst": 0.0, "gst_rate": 18.0, "already_covered": True}]
    frac = 10 / 30
    due = round(1180 * frac, 2)
    b = PB.topup_breakup(lines, frac, due, 10, 30)
    adds_up(b)
    assert [i["amount"] for i in b["items"]] == [333.33] and b["total"] == 393.33
    assert "10 day(s) left" in b["notes"][0]


# ------------------------------------------------------------------ the real booking quote end to end
import server as S

USER = {"id": "u1", "name": "Asha K", "mobile": "9000000001"}


@pytest_asyncio.fixture
async def shop():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = S.db = d
    await d.services.insert_one({"id": "bath", "name": "Bathroom Care", "price": 328, "member_price": 299, "gst_rate": 18, "unit_label": "bathroom",
                                 "active": True, "one_time_enabled": True, "min_units": 1, "max_units": 5, "duration_mins": 60})
    await d.addons.insert_many([{"id": "a1", "name": "Mirror polish", "price": 99, "gst_rate": 18, "active": True, "service_ids": ["bath"], "max_qty": 2},
                                {"id": "a2", "name": "Tap shine", "price": 49, "gst_rate": 5, "active": True, "service_ids": ["bath"], "max_qty": 2}])
    await d.households.insert_one({"id": "h1", "user_id": "u1", "name": "Home"})
    await d.settings.insert_one({**core.DEFAULT_SETTINGS, "platform_fee": 29, "platform_fee_gst_rate": 18})
    return d


def qin(units=2, *addons):
    return S.QuoteIn(service_id="bath", household_id="h1", units=units, date=core.today_ist().isoformat(), slot="10:00", addons=[S.AddonSel(id=i, qty=q) for i, q in addons])


async def test_booking_quote_carries_a_balanced_breakup_for_a_non_member(shop):
    q = await S.build_quote(USER, qin(2, ("a1", 1), ("a2", 2)))
    b = q["breakup"]
    adds_up(b)
    assert b["total"] == q["total"] and b["taxable"] == q["subtotal"] and b["gst_total"] == q["gst"]
    assert [i["name"] for i in b["items"]] == ["Bathroom Care · 2 bathroom(s)", "Mirror polish", "Tap shine", "Platform fee"]
    assert b["discounts"] == [] and {g["rate"] for g in b["gst"]} == {5.0, 18.0}


async def test_booking_quote_for_a_member_shows_member_price_credit_and_no_fee(shop):
    today = core.today_ist().isoformat()
    await shop.plans.insert_one({"id": "p", "name": "Member", "active": True, "free_addons_per_month": 1})
    await shop.memberships.insert_one({"id": "m1", "user_id": "u1", "plan_id": "p", "status": "active", "start_date": today, "end_date": "2099-01-01",
                                       "plan_snapshot": {"name": "Member"}, "entitlements": [], "visits_total": 0, "household_id": "h1"})
    q = await S.build_quote(USER, qin(2, ("a1", 1), ("a2", 1)))
    b = q["breakup"]
    adds_up(b)
    got = {d["key"]: d["amount"] for d in b["discounts"]}
    assert got == {"member_price": 58.0, "free_addon": 99.0}              # (328 - 299) x 2, and the most valuable add-on is free
    assert all(i["kind"] != "platform_fee" for i in b["items"]) and b["total"] == q["total"]
