"""Vendor crew: created by the vendor, kept out of in-house work, banned/blacklisted by admin with jobs handed back."""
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
import crew as C
import partners as P

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
VENDOR = {"id": "v1", "name": "Sharma Services", "role": "partner", "partner": {"type": "vendor", "vendor": {"business_name": "Sharma Services", "verification": {"status": "verified"}}}}


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = C.db = P.db = d
    await d.users.insert_many([{**VENDOR, "status": "active", "mobile": "9000000010"}, {**ADMIN, "status": "active", "mobile": "9000000099"}])
    return d


def cin(name="Mohan", mobile="9111111111", **kw):
    return C.CrewIn(name=name, mobile=mobile, pin="1234", **kw)


async def test_vendor_creates_crew_and_sees_only_their_own(db):
    c = await C.add_crew(cin(employment="part_time"), VENDOR)
    assert c["employment"] == "part_time" and c["status"] == "active"
    u = await db.users.find_one({"id": c["id"]})
    assert u["role"] == "partner" and u["partner"]["type"] == "crew" and u["partner"]["vendor_id"] == "v1" and u.get("pin_hash")
    other = {**VENDOR, "id": "v2"}
    assert await C.my_crew(other) == []
    assert [x["name"] for x in await C.my_crew(VENDOR)] == ["Mohan"]


async def test_unverified_vendor_cannot_add_crew(db):
    v = {**VENDOR, "partner": {"type": "vendor", "vendor": {"verification": {"status": "pending"}}}}
    with pytest.raises(HTTPException) as e:
        await C.add_crew(cin(), v)
    assert e.value.status_code == 403


async def test_duplicate_mobile_and_pin_required(db):
    await C.add_crew(cin(), VENDOR)
    with pytest.raises(HTTPException) as e:
        await C.add_crew(cin("Other", "9111111111"), VENDOR)
    assert e.value.status_code == 409
    with pytest.raises(HTTPException):
        await C.add_crew(C.CrewIn(name="NoPin", mobile="9222222222"), VENDOR)


async def test_crew_are_not_in_house_partners(db):
    c = await C.add_crew(cin(), VENDOR)
    human = await P.list_partners(type="human", admin=ADMIN)
    assert c["id"] not in [x["id"] for x in human]
    crew = await P.list_partners(type="crew", admin=ADMIN)
    assert [x["id"] for x in crew] == [c["id"]] and crew[0]["vendor_id"] == "v1"
    await db.users.update_one({"id": c["id"]}, {"$set": {"partner.categories": ["bathroom"]}})
    assert c["id"] not in [x["id"] for x in await core.category_partners("bathroom")]      # never auto-assigned TezHelp bookings


async def test_ban_blacklists_and_blocks_readding(db):
    c = await C.add_crew(cin(), VENDOR)
    out = await C.ban_partner(c["id"], C.BanIn(reason="Misbehaved with a customer", blacklist=True), ADMIN)
    assert out["ok"]
    u = await db.users.find_one({"id": c["id"]})
    assert u["status"] == "banned" and u["session_version"] == 1 and u["partner"]["ban"]["blacklist"] is True
    with pytest.raises(HTTPException) as e:
        await C.add_crew(cin("Mohan again", "9111111111"), VENDOR)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException):
        await C.edit_crew(c["id"], cin(), VENDOR)          # the vendor cannot revive a banned member
    assert len(await C.blacklist(ADMIN)) == 1
    await C.unban_partner(c["id"], C.UnbanIn(), ADMIN)
    assert (await db.users.find_one({"id": c["id"]}))["status"] == "active" and await C.blacklist(ADMIN) == []


async def test_ban_hands_back_unstarted_jobs_and_flags_live_ones(db):
    c = await C.add_crew(cin(), VENDOR)
    await db.vendor_leads.insert_many([
        {"id": "l1", "vendor_id": "v1", "crew_id": c["id"], "crew_name": "Mohan", "status": "won", "progress": "assigned"},
        {"id": "l2", "vendor_id": "v1", "crew_id": c["id"], "crew_name": "Mohan", "status": "started", "progress": "started"}])
    out = await C.ban_partner(c["id"], C.BanIn(reason="Fake identity documents"), ADMIN)
    assert out["released"] == 1 and out["live"] == 1
    l1, l2 = await db.vendor_leads.find_one({"id": "l1"}), await db.vendor_leads.find_one({"id": "l2"})
    assert "crew_id" not in l1 and l1["needs_admin"] is True
    assert l2["crew_id"] == c["id"] and l2["needs_admin"] is True


async def test_banning_a_vendor_suspends_crew_and_unban_restores(db):
    c = await C.add_crew(cin(), VENDOR)
    out = await C.ban_partner("v1", C.BanIn(reason="Fraudulent invoices"), ADMIN)
    assert out["crew_suspended"] == 1 and (await db.users.find_one({"id": c["id"]}))["status"] == "banned"
    out = await C.unban_partner("v1", C.UnbanIn(), ADMIN)
    assert out["crew_restored"] == 1 and (await db.users.find_one({"id": c["id"]}))["status"] == "active"


async def test_in_house_partner_ban_unassigns_and_flags_when_nobody_else(db):
    await db.users.insert_one({"id": "p1", "name": "Ravi", "role": "partner", "status": "active", "mobile": "9333333333", "partner": {"type": "human"}})
    await db.bookings.insert_one({"id": "b1", "code": "TZ1", "assigned_to": "p1", "assigned_name": "Ravi", "status": "confirmed", "progress": "assigned", "service_id": "s", "date": "2099-01-01", "slot": "10:00", "history": []})
    out = await C.ban_partner("p1", C.BanIn(reason="Repeated no-shows"), ADMIN)
    b = await db.bookings.find_one({"id": "b1"})
    assert out["released"] == 1 and b["assigned_to"] == "" and b["needs_admin"] is True
