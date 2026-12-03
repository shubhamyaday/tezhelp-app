"""Part-time human partners are paid per completed job and can see it; full-time partners are on salary and see no earnings."""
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
import partner_pay as PP
import partners as P

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = P.db = PP.db = d
    await d.services.insert_many([{"id": "s1", "category": "bathroom"}, {"id": "s2", "category": "kitchen"}])
    await d.users.insert_many([
        {"id": "pt", "name": "Ravi", "role": "partner", "status": "active", "mobile": "1", "partner": {"type": "human", "engagement": "part_time", "categories": ["bathroom", "kitchen"], "pay": {"per_job": 300, "by_category": {"kitchen": 450}}}},
        {"id": "ft", "name": "Sita", "role": "partner", "status": "active", "mobile": "2", "partner": {"type": "human", "engagement": "full_time", "categories": ["bathroom"]}}])
    for i, (sid, pid) in enumerate([("s1", "pt"), ("s2", "pt"), ("s1", "ft")]):
        await d.bookings.insert_one({"id": f"b{i}", "code": f"TZ{i}", "service_id": sid, "service_name": "Svc", "date": "2026-12-0%d" % (i + 1), "assigned_to": pid})
    return d


async def test_pay_is_recorded_once_with_category_override_and_none_for_full_time(d):
    for bid, pid in (("b0", "pt"), ("b1", "pt"), ("b2", "ft")):
        b, u = await d.bookings.find_one({"id": bid}), await d.users.find_one({"id": pid})
        await PP.record_job_pay(b, u)
        await PP.record_job_pay(await d.bookings.find_one({"id": bid}), u)        # repeat: no second record
    assert (await d.bookings.find_one({"id": "b0"}))["partner_pay"]["amount"] == 300
    assert (await d.bookings.find_one({"id": "b1"}))["partner_pay"]["amount"] == 450
    assert "partner_pay" not in await d.bookings.find_one({"id": "b2"})


async def test_rate_change_does_not_alter_earned_pay(d):
    await PP.record_job_pay(await d.bookings.find_one({"id": "b0"}), await d.users.find_one({"id": "pt"}))
    await d.users.update_one({"id": "pt"}, {"$set": {"partner.pay.per_job": 999}})
    assert (await d.bookings.find_one({"id": "b0"}))["partner_pay"]["amount"] == 300


async def test_earnings_page_for_part_time_and_full_time(d):
    r0 = await PP.my_earnings(await d.users.find_one({"id": "ft"}))                     # salaried: the page exists but is empty until an incentive is earned
    assert r0["due"] == 0 and r0["jobs"] == []
    await PP.record_job_pay(await d.bookings.find_one({"id": "b1"}), await d.users.find_one({"id": "pt"}))
    r = await PP.my_earnings(await d.users.find_one({"id": "pt"}))
    assert r["due"] == 450 and r["jobs"][0]["paid"] is False
    assert P.partner_card(await d.users.find_one({"id": "ft"}))["shows_earnings"] is True and P.partner_card(await d.users.find_one({"id": "pt"}))["shows_earnings"] is True


async def test_payout_pays_everything_once_and_includes_adjustments(d):
    for bid in ("b0", "b1"):
        await PP.record_job_pay(await d.bookings.find_one({"id": bid}), await d.users.find_one({"id": "pt"}))
    await PP.add_adjustment("pt", PP.AdjustIn(amount=-50, reason="Late arrival"), ADMIN)
    out = await PP.pay_out("pt", PP.PayoutIn(method="upi", reference="UTR123"), ADMIN)
    assert out["amount"] == 700 and out["jobs"] == 2
    with pytest.raises(HTTPException) as e:
        await PP.pay_out("pt", PP.PayoutIn(method="upi", reference="UTR124"), ADMIN)
    assert e.value.status_code == 409
    r = await PP.my_earnings(await d.users.find_one({"id": "pt"}))
    assert r["due"] == 0 and r["paid_total"] == 750 and len(r["payouts"]) == 1


async def test_admin_saves_pay_for_part_time_only(d):
    body = P.PartnerIn(name="New Part", mobile="9000000077", pin="1234", categories=["bathroom"], engagement="part_time", pay_per_job=0)
    with pytest.raises(HTTPException):
        await P.create_partner(body, ADMIN)
    c = await P.create_partner(P.PartnerIn(name="New Part", mobile="9000000077", pin="1234", categories=["bathroom"], engagement="part_time", pay_per_job=250, pay_by_category={"bathroom": 300, "other": 99}), ADMIN)
    assert c["pay"] == {"per_job": 250.0, "by_category": {"bathroom": 300.0}, "by_service": {}}
    f = await P.create_partner(P.PartnerIn(name="Full One", mobile="9000000078", pin="1234", categories=["bathroom"], engagement="full_time", pay_per_job=500, salary_monthly=30000), ADMIN)
    assert f["pay"] == {"per_job": 0, "by_category": {}, "by_service": {}}


# ---------------------------------------------------------------- per-unit incentive for full-time partners
def lines(*qtys):
    return [{"kind": "service", "qty": qtys[0]}, {"kind": "extra_units", "qty": qtys[1] if len(qtys) > 1 else 0}, {"kind": "addon", "qty": 5}, {"kind": "platform_fee", "qty": 1}]


async def test_full_time_partner_earns_the_incentive_per_unit(d):
    await d.bookings.update_one({"id": "b2"}, {"$set": {"lines": lines(3), "incentive_per_unit": 50}})
    await PP.record_job_pay(await d.bookings.find_one({"id": "b2"}), await d.users.find_one({"id": "ft"}))
    p = (await d.bookings.find_one({"id": "b2"}))["partner_pay"]
    assert p["amount"] == 150 and p["source"] == "incentive" and p["units"] == 3 and p["per_unit"] == 50      # 3 bathrooms x ₹50, add-ons and fees don't count
    r = await PP.my_earnings(await d.users.find_one({"id": "ft"}))
    assert r["due"] == 150 and r["jobs"][0]["source"] == "incentive"
    out = await PP.pay_out("ft", PP.PayoutIn(method="upi", reference="UTR900"), ADMIN)
    assert out["amount"] == 150


async def test_extra_units_count_and_no_rate_means_no_incentive(d):
    await d.bookings.update_one({"id": "b2"}, {"$set": {"lines": lines(1, 2), "incentive_per_unit": 40}})
    await PP.record_job_pay(await d.bookings.find_one({"id": "b2"}), await d.users.find_one({"id": "ft"}))
    assert (await d.bookings.find_one({"id": "b2"}))["partner_pay"]["amount"] == 120
    await d.bookings.update_one({"id": "b0"}, {"$set": {"lines": lines(2)}})
    await d.users.update_one({"id": "pt"}, {"$set": {"partner.engagement": "full_time"}})
    await PP.record_job_pay(await d.bookings.find_one({"id": "b0"}), await d.users.find_one({"id": "pt"}))
    assert "partner_pay" not in await d.bookings.find_one({"id": "b0"})          # the service has no incentive


async def test_old_bookings_use_the_service_rate_and_a_later_change_does_not_alter_earned_incentive(d):
    await d.services.update_one({"id": "s1"}, {"$set": {"incentive_per_unit": 30}})
    await d.bookings.update_one({"id": "b2"}, {"$set": {"lines": lines(2)}})
    await PP.record_job_pay(await d.bookings.find_one({"id": "b2"}), await d.users.find_one({"id": "ft"}))
    await d.services.update_one({"id": "s1"}, {"$set": {"incentive_per_unit": 999}})
    assert (await d.bookings.find_one({"id": "b2"}))["partner_pay"]["amount"] == 60


async def test_job_view_shows_the_incentive_before_and_after(d):
    ft, pt = await d.users.find_one({"id": "ft"}), await d.users.find_one({"id": "pt"})
    v = P.job_view({"id": "b", "lines": lines(3), "incentive_per_unit": 50}, ft)
    assert v["incentive"] == {"per_unit": 50.0, "units": 3, "amount": 150.0}
    assert "incentive" not in P.job_view({"id": "b", "lines": lines(3)}, ft)                                  # no rate on the service
    assert "incentive" not in P.job_view({"id": "b", "lines": lines(3), "incentive_per_unit": 50}, pt)       # part-time partners are paid per job instead


# ---------------------------------------------------------------- part-time pay per service: per visit + per unit
async def test_service_rate_is_per_visit_plus_per_unit_and_beats_category_and_default(d):
    await d.users.update_one({"id": "pt"}, {"$set": {"partner.pay.by_service": {"s1": {"per_visit": 100, "per_unit": 60}}}})
    await d.bookings.update_one({"id": "b0"}, {"$set": {"lines": lines(3)}})
    await PP.record_job_pay(await d.bookings.find_one({"id": "b0"}), await d.users.find_one({"id": "pt"}))
    p = (await d.bookings.find_one({"id": "b0"}))["partner_pay"]
    assert p["amount"] == 280 and p["source"] == "service" and p["units"] == 3 and p["per_visit"] == 100 and p["per_unit"] == 60     # 100 + 3 x 60
    await PP.record_job_pay(await d.bookings.find_one({"id": "b1"}), await d.users.find_one({"id": "pt"}))                         # s2 has no service rate: category rate
    assert (await d.bookings.find_one({"id": "b1"}))["partner_pay"]["amount"] == 450


async def test_visit_only_and_unit_only_rates(d):
    for rates, want in (({"per_visit": 150, "per_unit": 0}, 150), ({"per_visit": 0, "per_unit": 70}, 140)):
        await d.bookings.update_one({"id": "b0"}, {"$set": {"lines": lines(2)}, "$unset": {"partner_pay": ""}})
        await d.users.update_one({"id": "pt"}, {"$set": {"partner.pay.by_service": {"s1": rates}}})
        await PP.record_job_pay(await d.bookings.find_one({"id": "b0"}), await d.users.find_one({"id": "pt"}))
        assert (await d.bookings.find_one({"id": "b0"}))["partner_pay"]["amount"] == want


async def test_admin_can_save_service_rates_without_a_default_and_bad_ones_are_dropped(d):
    await d.services.insert_one({"id": "s9", "category": "garden"})
    body = P.PartnerIn(name="Per Svc", mobile="9000000055", pin="1234", categories=["bathroom"], engagement="part_time",
                       pay_by_service={"s1": P.ServiceRate(per_visit=100, per_unit=50), "s9": P.ServiceRate(per_unit=10), "zz": P.ServiceRate(per_visit=5)})
    c = await P.create_partner(body, ADMIN)
    assert c["pay"]["per_job"] == 0 and c["pay"]["by_service"] == {"s1": {"per_visit": 100.0, "per_unit": 50.0}}      # s9 is not in their categories, zz does not exist
    with pytest.raises(HTTPException):
        await P.create_partner(P.PartnerIn(name="Nothing", mobile="9000000056", pin="1234", categories=["bathroom"], engagement="part_time"), ADMIN)


# ---------------------------------------------------------------- the cost of a booking is known as soon as a partner is allocated
async def test_allocating_a_partner_records_their_pay_as_the_booking_cost_and_completion_makes_it_real(d):
    async def quiet(*a, **k):
        return None
    P.notify = quiet
    await d.users.update_one({"id": "pt"}, {"$set": {"partner.pay.by_service": {"s1": {"per_visit": 100, "per_unit": 60}}}})
    await d.services.update_one({"id": "s1"}, {"$set": {"incentive_per_unit": 50}})
    await d.bookings.update_one({"id": "b0"}, {"$set": {"lines": lines(3), "status": "confirmed", "incentive_per_unit": 50, "service_name": "Svc", "slot": "10:00"}})
    pt, ft = await d.users.find_one({"id": "pt"}), await d.users.find_one({"id": "ft"})
    assert await P.assign(await d.bookings.find_one({"id": "b0"}), pt, "test")
    plan = (await d.bookings.find_one({"id": "b0"}))["partner_cost_plan"]
    assert plan["amount"] == 280 and plan["source"] == "service" and plan["partner_id"] == "pt"            # 100 + 3 x 60
    assert await P.assign(await d.bookings.find_one({"id": "b0"}), ft, "test")                              # moved to a full-time partner: the incentive instead
    plan = (await d.bookings.find_one({"id": "b0"}))["partner_cost_plan"]
    assert plan["amount"] == 150 and plan["source"] == "incentive" and plan["partner_id"] == "ft"
    assert await P.assign(await d.bookings.find_one({"id": "b0"}), None, "test")                            # unassigned: no cost
    assert "partner_cost_plan" not in await d.bookings.find_one({"id": "b0"})
    assert await P.assign(await d.bookings.find_one({"id": "b0"}), pt, "test")
    await PP.record_job_pay(await d.bookings.find_one({"id": "b0"}), pt)
    done = await d.bookings.find_one({"id": "b0"})
    assert done["partner_pay"]["amount"] == 280 and "partner_cost_plan" not in done
