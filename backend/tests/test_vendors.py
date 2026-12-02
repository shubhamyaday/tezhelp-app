"""Partner types (human / vendor) and the vendor quote flow."""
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
import partners as PT
import vendors as VD

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "adm", "name": "Ops", "role": "admin"}
ALL = {k: True for k in PT.VENDOR_CHECKS}


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, PT, VD):
        m.db = d
    await d.users.insert_one({"id": "adm", "name": "Ops", "role": "admin", "status": "active", "mobile": "+919999999999"})
    await d.users.insert_one({"id": "cust", "name": "Aarav", "role": "customer", "status": "active", "mobile": "+919800000001"})
    await d.households.insert_one({"id": "h1", "user_id": "cust", "flat": "4B", "society": "Green Residency", "locality": "Vasant Vihar", "city": "Gurugram", "pincode": "122001", "access_instructions": "Guard has key"})
    await d.te_requests.insert_one({"_id": "TZR1", "customer_id": "cust", "home_id": "h1", "category": "appliance_repair", "description": "AC not cooling in bedroom",
                                    "status": "sourcing", "urgency": "normal", "approval": None, "provider": None})
    return d


def vend(mobile="9811111111", name="Cool Air Services", **kw):
    v = PT.VendorIn(business_name=name, contact_person="Raj", checks=kw.pop("checks", ALL), verified=kw.pop("verified", True), **kw)
    return PT.PartnerIn(name="Raj Kumar", mobile=mobile, pin="1234", type="vendor", categories=["Appliance Repair", "AC"], vendor=v)


async def make_vendor(db, **kw):
    c = await PT.create_partner(vend(**kw), ADMIN)
    return await db.users.find_one({"id": c["id"]})


async def test_vendor_creation_and_verification_rules(db):
    u = await make_vendor(db)
    assert u["partner"]["type"] == "vendor" and u["partner"]["categories"] == ["ac", "appliance_repair"]
    assert u["partner"]["vendor"]["verification"]["status"] == "verified"
    with pytest.raises(HTTPException) as e:   # can't verify with checks missing
        await PT.create_partner(vend("9822222222", checks={"identity": True}), ADMIN)
    assert e.value.status_code == 400
    with pytest.raises(HTTPException):          # business name required
        await PT.create_partner(PT.PartnerIn(name="Raj", mobile="9833333333", pin="1234", type="vendor", vendor=PT.VendorIn()), ADMIN)


async def test_type_cannot_change_and_list_filters(db):
    v = await make_vendor(db)
    h = await PT.create_partner(PT.PartnerIn(name="Ravi Kumar", mobile="9844444444", pin="1234", categories=["Bathroom"], engagement="part_time"), ADMIN)
    assert h["type"] == "human" and h["engagement"] == "part_time"
    assert [p["id"] for p in await PT.list_partners(type="vendor", admin=ADMIN)] == [v["id"]]
    assert [p["id"] for p in await PT.list_partners(type="human", admin=ADMIN)] == [h["id"]]
    with pytest.raises(HTTPException):
        await PT.update_partner(v["id"], PT.PartnerIn(name="Raj Kumar", mobile="9811111111", type="human"), ADMIN)


async def test_vendors_never_get_booking_jobs_or_capacity(db):
    await make_vendor(db)
    await PT.create_partner(PT.PartnerIn(name="Ravi", mobile="9844444444", pin="1234", categories=["appliance_repair"]), ADMIN)
    pool = await core.category_partners("appliance_repair")
    assert [p["name"] for p in pool] == ["Ravi"]


async def test_full_quote_flow_with_redaction(db):
    v = await make_vendor(db)
    other = await make_vendor(db, mobile="9855555555", name="Chill Fix")
    # lead goes only to chosen, verified vendors
    assert (await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"], other["id"]]), ADMIN))["sent"] == 2
    assert (await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"]]), ADMIN))["sent"] == 0   # no duplicates
    mine = await VD.my_leads(v)
    lead = mine["leads"][0]
    assert lead["area"] == "Vasant Vihar, Gurugram" and "job" not in lead
    assert "4B" not in str(lead) and "919800000001" not in str(lead)     # no address / phone before award
    q = await VD.send_quote(lead["id"], VD.QuoteIn(amount_inr=2000, note="Gas top-up and service"), v)
    assert q["status"] == "quoted"
    await VD.send_quote((await VD.my_leads(other))["leads"][0]["id"], VD.QuoteIn(amount_inr=2400, note="Full service"), other)
    out = await VD.award(lead["id"], ADMIN)
    assert out["suggested_price_inr"] == 2300 and out["provider_name"] == "Cool Air Services"   # 2000 + 15%
    assert (await db.te_requests.find_one({"_id": "TZR1"}))["provider"]["id"] == v["id"]
    won = await VD.my_lead(lead["id"], v)
    assert won["job"]["address"].startswith("4B, Green Residency") and won["job"]["customer_mobile"] == "+919800000001"
    lost = (await VD.my_leads(other))["leads"][0]
    assert lost["status"] == "lost" and "job" not in lost
    with pytest.raises(HTTPException):   # second award refused
        await VD.award(lost["id"], ADMIN)
    done = await VD.post_update(lead["id"], VD.UpdateIn(text="Work finished", done=True), v)
    assert done["status"] == "work_done"


async def test_guards(db):
    v = await make_vendor(db)
    pending = await make_vendor(db, mobile="9866666666", name="Pending Co", verified=False, checks={})
    with pytest.raises(HTTPException) as e:
        await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[pending["id"]]), ADMIN)
    assert "verified" in e.value.detail
    await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"]]), ADMIN)
    lid = (await VD.my_leads(v))["leads"][0]["id"]
    with pytest.raises(HTTPException):   # can't award without a quote
        await VD.award(lid, ADMIN)
    with pytest.raises(HTTPException):   # nor post updates before being awarded
        await VD.post_update(lid, VD.UpdateIn(text="hello"), v)
    # another vendor can't touch this lead
    other = await make_vendor(db, mobile="9877777777", name="Other")
    with pytest.raises(HTTPException) as e:
        await VD.send_quote(lid, VD.QuoteIn(amount_inr=100, note="steal it"), other)
    assert e.value.status_code == 404
    # closed requests stop taking quotes
    await db.te_requests.update_one({"_id": "TZR1"}, {"$set": {"status": "cancelled"}})
    with pytest.raises(HTTPException):
        await VD.send_quote(lid, VD.QuoteIn(amount_inr=100, note="too late"), v)
    # human partners can't use vendor endpoints
    with pytest.raises(HTTPException) as e:
        await VD.vendor_only({"id": "h", "role": "partner", "partner": {"type": "human"}})
    assert e.value.status_code == 403
