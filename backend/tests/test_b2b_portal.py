import asyncio
import os
from datetime import date, datetime

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "portal_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from starlette.requests import Request

import auth_routes as AU
import b2b as B
import b2b_attendance as A
import b2b_billing as BL
import b2b_checklist as CL
import b2b_portal as P
import b2b_tickets as T
import core

ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
NOW = datetime(2026, 12, 8, 10, 0, tzinfo=core.IST)


def req():
    return Request({"type": "http", "headers": [], "client": ("1.2.3.4", 1), "method": "POST", "path": "/"})


async def setup():
    d = AsyncMongoMockClient()["portal_test"]
    for m in (core, AU, B, A, BL, CL, T, P):
        m.db = d
    for m in (A, BL, CL, T, P):
        m.ist_now = lambda: NOW
        m.today_ist = lambda: date(2026, 12, 8)
    core._RATE = getattr(core, "_RATE", {})
    return d


def signup_body(**kw):
    return P.SignupIn(**{"company": "Acme Pvt Ltd", "contact_name": "Rita Shah", "mobile": "9811111111", "pin": "4321", **kw})


async def me_of(d, cid):
    u = await d.users.find_one({"role": "client", "client_id": cid}, {"_id": 0})
    return await P.client_only({**u})


def test_signup_to_portal():
    async def go():
        d = await setup()
        await d.users.insert_one({"id": "a1", "role": "admin", "status": "active", "name": "Admin"})
        r = await P.signup(signup_body(), req())
        assert r["token"] and r["user"]["role"] == "client"
        c = await d.b2b_clients.find_one({"name": "Acme Pvt Ltd"})
        assert c["status"] == "trial" and c["self_signup"]
        assert await d.notifications.count_documents({"user_id": "a1"}) == 1
        with pytest.raises(HTTPException) as e:
            await P.signup(signup_body(company="Other Co"), req())
        assert e.value.status_code == 409
        with pytest.raises(HTTPException):
            await P.signup(signup_body(mobile="9822222222"), req())          # same company name
        me = await me_of(d, c["id"])

        site = await P.add_site(B.SiteIn(name="Floor 3", address="Cyber Hub, Gurgaon", shift=B.Shift(days=[0, 1, 2, 3, 4], start="09:00", end="13:00")), me)
        st = await P.add_staff(P.OfficeStaffIn(name="Meena", mobile="9833333333", pin="1111", kind="cleaner"), me)
        with pytest.raises(HTTPException):
            await P.add_staff(P.OfficeStaffIn(name="Dup", mobile="9833333333", pin="1111"), me)
        s2 = await P.assign(site["id"], P.AssignIn(partner_id=st["id"], role="cleaner"), me)
        assert s2["staff"][0]["name"] == "Meena"
        u = await d.users.find_one({"id": st["id"]})
        assert u["role"] == "partner" and u["client_id"] == c["id"]

        await d.b2b_sites.update_one({"id": site["id"]}, {"$set": {"staff.0.since": "2026-12-01T00:00:00"}})
        att = await P.attendance(None, me)
        assert att["counts"]["expected"] == 1
        cl = await P.checklists(None, me)
        assert cl["total"] > 0
        tk = await P.raise_ticket(site_id=site["id"], title="Tap leaking", description="", category="plumbing", priority="normal", file=None, me=me)
        assert "cost" not in tk
        assert len(await P.tickets("active", me)) == 1
        await P.cancel_ticket(tk["id"], me)
        assert len(await P.tickets("done", me)) == 1
    asyncio.run(go())


def test_isolation_and_invoices():
    async def go():
        d = await setup()
        await P.signup(signup_body(), req())
        await P.signup(signup_body(company="Beta Ltd", mobile="9844444444"), req())
        c1 = (await d.b2b_clients.find_one({"name": "Acme Pvt Ltd"}))["id"]
        c2 = (await d.b2b_clients.find_one({"name": "Beta Ltd"}))["id"]
        m1, m2 = await me_of(d, c1), await me_of(d, c2)
        s2 = await P.add_site(B.SiteIn(name="Beta HQ", address="Sector 44, Gurgaon"), m2)
        st2 = await P.add_staff(P.OfficeStaffIn(name="Raj", mobile="9855555555", pin="2222", kind="technician"), m2)
        with pytest.raises(HTTPException):
            await P.edit_site(s2["id"], B.SiteIn(name="Hijack", address="Somewhere far"), m1)
        with pytest.raises(HTTPException):
            await P.assign(s2["id"], P.AssignIn(partner_id=st2["id"]), m1)
        with pytest.raises(HTTPException):
            await P.edit_staff(st2["id"], P.OfficeStaffIn(name="Xy", mobile="9855555555"), m1)
        s1 = await P.add_site(B.SiteIn(name="Acme HQ", address="Sector 29, Gurgaon"), m1)
        with pytest.raises(HTTPException):
            await P.assign(s1["id"], P.AssignIn(partner_id=st2["id"]), m1)       # someone else's staff
        await d.b2b_invoices.insert_many([
            {"id": "i1", "client_id": c1, "status": "issued", "total": 100, "month": "2026-11", "due_date": "2026-12-01"},
            {"id": "i2", "client_id": c1, "status": "draft", "total": 50, "month": "2026-12"},
            {"id": "i3", "client_id": c2, "status": "issued", "total": 70, "month": "2026-11"}])
        inv = await P.invoices(m1)
        assert [i["id"] for i in inv["invoices"]] == ["i1"] and inv["outstanding"] == 100 and inv["overdue"] == 100
        with pytest.raises(HTTPException):
            await P.invoice("i3", m1)
        with pytest.raises(HTTPException):
            await P.invoice("i2", m1)
        with pytest.raises(HTTPException):
            await P.client_only({"id": "x", "role": "partner"})
    asyncio.run(go())


def test_admin_sets_client_login():
    async def go():
        d = await setup()
        await d.b2b_clients.insert_one({"id": "c9", "name": "Zed", "status": "active"})
        assert (await P.client_login_get("c9", ADMIN))["exists"] is False
        r = await P.client_login_set("c9", P.ClientLoginIn(name="Zed Owner", mobile="9866666666", pin="5555"), ADMIN)
        assert r["exists"]
        u = await d.users.find_one({"role": "client", "client_id": "c9"})
        assert core.check_pin("5555", u["pin_hash"])
        await P.client_login_set("c9", P.ClientLoginIn(name="Zed Owner", mobile="9866666666", pin="7777"), ADMIN)
        u2 = await d.users.find_one({"id": u["id"]})
        assert core.check_pin("7777", u2["pin_hash"]) and u2["session_version"] == 1
        assert await d.users.count_documents({"role": "client"}) == 1
        with pytest.raises(HTTPException):
            await P.client_login_set("nope", P.ClientLoginIn(name="Zed Owner", mobile="9877777777", pin="5555"), ADMIN)
    asyncio.run(go())
