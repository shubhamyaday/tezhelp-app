"""Own-partner job flow: arrived step, start code, photo rules, on-site extras with approval and payment."""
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
import job_site as JS
import partners as P
import server as S
import site_otp as SO

pytestmark = pytest.mark.asyncio
PARTNER = {"id": "p1", "name": "Ravi Kumar", "role": "partner"}
CUSTOMER = {"id": "u1", "name": "Asha K", "mobile": "9000000001", "role": "customer"}
ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = P.db = JS.db = S.db = SO.db = d
    await d.users.insert_many([{**PARTNER, "status": "active"}, {**CUSTOMER, "status": "active"}, {**ADMIN, "status": "active"}])
    await d.services.insert_many([{"id": "bath", "name": "Bathroom Care", "price": 328, "gst_rate": 18, "unit_label": "per bathroom", "active": True, "max_units": 5, "sort": 1},
                                  {"id": "kit", "name": "Kitchen Care", "price": 398, "gst_rate": 18, "unit_label": "per kitchen", "active": True, "max_units": 2, "sort": 2}])
    await d.addons.insert_one({"id": "mir", "name": "Mirror polish", "price": 99, "gst_rate": 18, "active": True, "max_qty": 2, "service_ids": ["bath"]})
    await d.bookings.insert_one({"id": "b1", "code": "TZ1", "user_id": "u1", "assigned_to": "p1", "assigned_name": "Ravi Kumar", "service_name": "Bathroom Care", "service_id": "bath",
                                 "status": "confirmed", "progress": "assigned", "date": core.today_ist().isoformat(), "slot": "10:00", "partner_ack": {"status": "accepted"},
                                 "lines": [], "subtotal": 328, "gst": 59.04, "total": 387.04, "amount_paid": 387.04, "history": []})
    return d


async def step(s, otp=None):
    return await P.job_progress("b1", P.ProgressIn(step=s, otp=otp), PARTNER)


async def test_full_flow_needs_arrival_code_and_photos(db):
    await step("on_the_way")
    with pytest.raises(HTTPException):                       # cannot start from "on the way": must arrive first
        await step("started")
    await step("arrived")
    b = await db.bookings.find_one({"id": "b1"})
    code = SO.customer_code_view(b)["code"]
    assert len(code) == 4
    with pytest.raises(HTTPException) as e:
        await step("started", code)
    assert "before photo" in e.value.detail
    await db.bookings.update_one({"id": "b1"}, {"$push": {"photos": {"kind": "before", "url": "x"}}})
    with pytest.raises(HTTPException) as e:
        await step("started", "0000" if code != "0000" else "1111")
    assert e.value.status_code == 400
    out = await step("started", code)
    assert out["status"] == "in_progress"
    with pytest.raises(HTTPException) as e:
        await step("completed")
    assert "after photo" in e.value.detail
    await db.bookings.update_one({"id": "b1"}, {"$push": {"photos": {"kind": "after", "url": "y"}}})
    assert (await step("completed"))["status"] == "completed"


async def test_five_wrong_codes_lock_and_flag_admin(db):
    await db.bookings.update_one({"id": "b1"}, {"$set": {"progress": "arrived", "photos": [{"kind": "before", "url": "x"}]}})
    for _ in range(5):
        with pytest.raises(HTTPException):
            await step("started", "abcd")
    b = await db.bookings.find_one({"id": "b1"})
    assert b["needs_admin"] is True and SO.customer_code_view(b)["locked"] is True
    with pytest.raises(HTTPException) as e:
        await step("started", SO.start_code(b))
    assert e.value.status_code == 423
    await SO.regenerate(b)                                  # customer makes a new code
    b = await db.bookings.find_one({"id": "b1"})
    assert (await step("started", SO.start_code(b)))["status"] == "in_progress"


async def _arrived(db):
    await db.bookings.update_one({"id": "b1"}, {"$set": {"progress": "started", "status": "in_progress"}})


async def test_catalogue_extra_goes_to_customer_and_is_paid_into_the_booking(db):
    await _arrived(db)
    x = await JS.request_extra("b1", JS.ExtraIn(items=[JS.ExtraItemIn(kind="addon", ref_id="mir", qty=1), JS.ExtraItemIn(kind="service", ref_id="kit", qty=1)]), PARTNER)
    assert x["status"] == "pending_customer" and x["subtotal"] == pytest.approx(99 + 398) and x["total"] == pytest.approx(497 * 1.18, abs=0.01)
    with pytest.raises(HTTPException):                      # can't finish while it waits
        await P.job_progress("b1", P.ProgressIn(step="completed"), PARTNER)
    order = {"id": "o1", "ref_id": x["id"], "user_id": "u1", "amount": x["total"]}
    out = await JS.apply_extra_order(order)
    assert out["extra"]["status"] == "paid"
    b = await db.bookings.find_one({"id": "b1"})
    assert b["total"] == pytest.approx(387.04 + x["total"], abs=0.01) and b["extras_total"] == pytest.approx(x["total"], abs=0.01) and len(b["lines"]) == 2
    await JS.apply_extra_order(order)                      # a repeated callback adds nothing
    assert (await db.bookings.find_one({"id": "b1"}))["total"] == b["total"]


async def test_custom_extra_needs_admin_first(db):
    await _arrived(db)
    x = await JS.request_extra("b1", JS.ExtraIn(items=[JS.ExtraItemIn(kind="custom", name="Replace tap washer", price=250)]), PARTNER)
    assert x["status"] == "pending_admin" and x["custom"] is True
    assert await JS.customer_extras("b1", CUSTOMER) == []                     # customer sees nothing yet
    out = await JS.admin_decide_extra(x["id"], JS.DecisionIn(approve=True), ADMIN)
    assert out["status"] == "pending_customer"
    assert len(await JS.customer_extras("b1", CUSTOMER)) == 1
    with pytest.raises(HTTPException):
        await JS.admin_decide_extra(x["id"], JS.DecisionIn(approve=False), ADMIN)    # already handled


async def test_admin_rejection_and_customer_decline_close_it(db):
    await _arrived(db)
    x = await JS.request_extra("b1", JS.ExtraIn(items=[JS.ExtraItemIn(kind="custom", name="Deep scrub", price=300)]), PARTNER)
    assert (await JS.admin_decide_extra(x["id"], JS.DecisionIn(approve=False, note="Too high"), ADMIN))["status"] == "rejected"
    y = await JS.request_extra("b1", JS.ExtraIn(items=[JS.ExtraItemIn(kind="addon", ref_id="mir")]), PARTNER)
    await JS.customer_decline_extra("b1", y["id"], JS.DeclineIn(reason="No thanks"), CUSTOMER)
    assert (await db.booking_extras.find_one({"id": y["id"]}))["status"] == "declined"


async def test_extras_only_when_partner_is_at_the_door_and_limits(db):
    with pytest.raises(HTTPException):                                        # still "assigned"
        await JS.request_extra("b1", JS.ExtraIn(items=[JS.ExtraItemIn(kind="addon", ref_id="mir")]), PARTNER)
    await _arrived(db)
    with pytest.raises(HTTPException):
        await JS.request_extra("b1", JS.ExtraIn(items=[JS.ExtraItemIn(kind="custom", name="x", price=10)]), PARTNER)      # name too short
    for _ in range(3):
        await JS.request_extra("b1", JS.ExtraIn(items=[JS.ExtraItemIn(kind="addon", ref_id="mir")]), PARTNER)
    with pytest.raises(HTTPException):
        await JS.request_extra("b1", JS.ExtraIn(items=[JS.ExtraItemIn(kind="addon", ref_id="mir")]), PARTNER)             # too many waiting


async def test_partner_sees_extras_and_rating(db):
    await _arrived(db)
    await JS.request_extra("b1", JS.ExtraIn(items=[JS.ExtraItemIn(kind="addon", ref_id="mir")]), PARTNER)
    await db.reviews.insert_one({"booking_id": "b1", "rating": 5, "comment": "Great"})
    j = (await P.partner_jobs(PARTNER))["today"][0]
    assert len(j["extras"]) == 1 and j["review"]["rating"] == 5
