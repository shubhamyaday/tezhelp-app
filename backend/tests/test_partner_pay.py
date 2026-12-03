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


async def test_only_part_time_sees_earnings(d):
    with pytest.raises(HTTPException) as e:
        await PP.my_earnings(await d.users.find_one({"id": "ft"}))
    assert e.value.status_code == 404
    await PP.record_job_pay(await d.bookings.find_one({"id": "b1"}), await d.users.find_one({"id": "pt"}))
    r = await PP.my_earnings(await d.users.find_one({"id": "pt"}))
    assert r["due"] == 450 and r["jobs"][0]["paid"] is False
    assert P.partner_card(await d.users.find_one({"id": "ft"}))["shows_earnings"] is False and P.partner_card(await d.users.find_one({"id": "pt"}))["shows_earnings"] is True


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
    assert c["pay"] == {"per_job": 250.0, "by_category": {"bathroom": 300.0}}
    f = await P.create_partner(P.PartnerIn(name="Full One", mobile="9000000078", pin="1234", categories=["bathroom"], engagement="full_time", pay_per_job=500, salary_monthly=30000), ADMIN)
    assert f["pay"] == {"per_job": 0, "by_category": {}} and f["shows_earnings"] is False
