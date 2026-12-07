"""Office clients, sites and staff: admin sets them up, a partner sees only their own live sites, and never the money."""
import asyncio
import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "b2b_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from pydantic import ValidationError

import b2b as B
import core

ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}


async def fresh():
    d = AsyncMongoMockClient()["b2b_test"]
    core.db = B.db = d
    for i, (n, t) in enumerate([("Meena", "human"), ("Ravi", "human"), ("Acme Vendors", "vendor")]):
        await d.users.insert_one({"id": f"p{i}", "name": n, "mobile": f"98000000{i:02d}", "role": "partner", "status": "active", "partner": {"type": t}})
    return d


def test_validation():
    with pytest.raises(ValidationError):
        B.ClientIn(name="Acme", gst_no="123")
    with pytest.raises(ValidationError):
        B.ClientIn(name="Acme", status="weird")
    with pytest.raises(ValidationError):
        B.SiteIn(name="Floor 3", address="Cyber City, Gurgaon", map_link="https://evil.example.com/x")
    with pytest.raises(ValidationError):
        B.Shift(days=[], start="09:00", end="13:00")
    with pytest.raises(ValidationError):
        B.Shift(start="9am")
    assert B.ClientIn(name="Acme", gst_no="06abcde1234f1z5").gst_no == "06ABCDE1234F1Z5"


def test_setup_assign_and_partner_view():
    async def go():
        d = await fresh()
        c = await B.create_client(B.ClientIn(name="Sharma & Rao", status="active", plan="Standard", monthly_fee=32000), ADMIN)
        with pytest.raises(HTTPException) as e:
            await B.create_client(B.ClientIn(name="sharma & rao"), ADMIN)
        assert e.value.status_code == 409
        s = await B.create_site(c["id"], B.SiteIn(name="3rd floor", address="Plot 5, Cyber City", map_link="https://maps.app.goo.gl/abc", ac_count=6, washrooms=2), ADMIN)
        pool = await B.staff_pool(ADMIN)
        assert [x["name"] for x in pool] == ["Meena", "Ravi"]                       # vendor businesses are not staff
        with pytest.raises(HTTPException):
            await B.assign_staff(s["id"], B.AssignIn(partner_id="p2"), ADMIN)       # a vendor
        await B.assign_staff(s["id"], B.AssignIn(partner_id="p0", role="cleaner"), ADMIN)
        await B.assign_staff(s["id"], B.AssignIn(partner_id="p1", role="supervisor"), ADMIN)
        with pytest.raises(HTTPException) as e:
            await B.assign_staff(s["id"], B.AssignIn(partner_id="p0"), ADMIN)
        assert e.value.status_code == 409
        mine = await B.my_sites({"id": "p0", "role": "partner"})
        assert len(mine) == 1 and mine[0]["client_name"] == "Sharma & Rao" and mine[0]["my_role"] == "cleaner"
        assert mine[0]["map_url"] == "https://maps.app.goo.gl/abc" and mine[0]["team"][0]["mobile"] == "9800000001"
        assert "monthly_fee" not in str(mine) and "gst" not in str(mine).lower()
        assert await B.my_sites({"id": "p2", "role": "partner"}) == []
        await B.update_client(c["id"], B.ClientIn(name="Sharma & Rao", status="paused"), ADMIN)
        assert await B.my_sites({"id": "p0", "role": "partner"}) == []              # a paused client's sites disappear
        await B.update_client(c["id"], B.ClientIn(name="Sharma & Rao", status="active"), ADMIN)
        await B.unassign_staff(s["id"], "p0", ADMIN)
        assert await B.my_sites({"id": "p0", "role": "partner"}) == []
        assert (await d.notifications.count_documents({"user_id": "p0"})) == 1
        lst = await B.list_clients(ADMIN)
        assert lst[0]["site_count"] == 1 and lst[0]["staff_count"] == 1
    asyncio.run(go())


def test_convert_enquiry_once():
    async def go():
        d = await fresh()
        await d.office_leads.insert_one({"id": "l1", "company": "Acme Pvt", "contact_name": "Ravi", "mobile": "9876543210", "area": "DLF", "size": "26-60", "plan": "Pro", "status": "new"})
        a = await B.convert_lead("l1", ADMIN)
        b = await B.convert_lead("l1", ADMIN)
        assert a["created"] and not b["created"] and a["client_id"] == b["client_id"]
        c = await d.b2b_clients.find_one({"id": a["client_id"]})
        assert c["status"] == "prospect" and c["plan"] == "Pro" and c["mobile"] == "9876543210"
        with pytest.raises(HTTPException):
            await B.convert_lead("nope", ADMIN)
    asyncio.run(go())
