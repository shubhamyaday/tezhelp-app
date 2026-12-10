import asyncio
import os
from datetime import date, datetime, timedelta

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "rep2_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from starlette.requests import Request

import auth_routes as AU
import b2b as B
import b2b_alerts as AL
import b2b_attendance as A
import b2b_billing as BL
import b2b_checklist as CL
import b2b_portal as P
import b2b_replace as R
import b2b_reports as RP
import b2b_tickets as T
import b2b_zones as Z
import web_push as W
import core

T0 = datetime(2026, 12, 8, 9, 20, tzinfo=core.IST)
ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}


def req():
    return Request({"type": "http", "headers": [], "client": ("1.2.3.4", 1), "method": "POST", "path": "/"})


async def setup():
    d = AsyncMongoMockClient()["rep2_test"]
    for m in (core, AU, B, AL, A, BL, CL, P, R, RP, T, Z, W):
        m.db = d
    for m in (A, AL, BL, CL, P, R, RP, T, Z):
        m.ist_now = lambda: T0
    for m in (A, AL, BL, CL, P, R, RP, T, Z):
        m.today_ist = lambda: date(2026, 12, 8)
    core._hits.clear()
    await d.users.insert_one({"id": "a1", "role": "admin", "status": "active", "name": "Admin"})
    await d.users.insert_one({"id": "tz1", "role": "partner", "status": "active", "name": "Rohit", "mobile": "9700000001", "partner": {"type": "human", "kind": "cleaner"}})
    await P.signup(P.SignupIn(company="Acme", contact_name="Rita Shah", mobile="9811111111", pin="4321"), req())
    c = await d.b2b_clients.find_one({"name": "Acme"})
    me = await P.client_only({**(await d.users.find_one({"role": "client"}, {"_id": 0}))})
    site = await P.add_site(B.SiteIn(name="Floor 3", address="Cyber Hub, Gurgaon", shift=B.Shift(days=[0, 1, 2, 3, 4], start="09:00", end="13:00")), me)
    st = await P.add_staff(P.OfficeStaffIn(name="Meena", mobile="9833333333", pin="1111"), me)
    await P.assign(site["id"], P.AssignIn(partner_id=st["id"]), me)
    await d.b2b_sites.update_one({"id": site["id"]}, {"$set": {"staff.0.since": "2026-12-01T00:00:00"}})
    staff = await d.users.find_one({"id": st["id"]}, {"_id": 0, "pin_hash": 0})
    return d, c, me, site, staff


def test_late_alert_and_replacement_flow():
    async def go():
        d, c, me, site, staff = await setup()
        await R.set_rates(R.RatesIn(cleaner=700, technician=1200), ADMIN)
        out = await AL.check_shifts(T0)
        assert out["alerted"] == 1
        offers = await R.my_replacements(me)
        assert len(offers) == 1 and offers[0]["status"] == "offered" and offers[0]["price"] == 700
        n = await d.notifications.find({"user_id": me["id"]}).to_list(5)
        assert any("Rs 700" in x["body"] and "60 minutes" in x["body"] for x in n)
        await AL.check_shifts(T0 + timedelta(minutes=5))                      # never twice
        assert len(await R.my_replacements(me)) == 1
        oid = offers[0]["id"]
        x = await R.accept(oid, me)
        assert x["status"] == "requested" and x["deadline"]
        with pytest.raises(HTTPException):
            await R.accept(oid, me)
        assert len(await R.admin_replacements(ADMIN)) == 1
        with pytest.raises(HTTPException):
            await R.assign_replacement(oid, R.AssignRepIn(partner_id=staff["id"]), ADMIN)    # office's own staff is not TezHelp cover
        await R.assign_replacement(oid, R.AssignRepIn(partner_id="tz1"), ADMIN)
        assert (await d.b2b_attendance.find_one({"partner_id": "tz1"}))["cover"] is True
        mine = await R.my_replacements(me)
        assert mine[0]["status"] == "assigned" and mine[0]["assigned_name"] == "Rohit"
        built = await BL._build({**(await d.b2b_clients.find_one({"id": c["id"]}, {"_id": 0}))}, "2026-12")
        assert any(l["kind"] == "replacement" and l["amount"] == 700 for l in built["lines"])
    asyncio.run(go())


def test_no_rate_means_no_offer_price():
    async def go():
        d, c, me, site, staff = await setup()
        await AL.check_shifts(T0)
        o = (await R.my_replacements(me))[0]
        assert o["status"] == "no_price"
        with pytest.raises(HTTPException):
            await R.accept(o["id"], me)
    asyncio.run(go())


def test_problems_office_or_tezhelp():
    async def go():
        d, c, me, site, staff = await setup()
        tk = await P.raise_ticket(site_id=site["id"], title="Tap leaking", description="", category="plumbing", priority="normal", file=None, me=me)
        assert tk["handler"] == "office" and not tk["overdue"]
        assert (await T.list_tickets("active", None, ADMIN))["tickets"] == []              # not in TezHelp's queue
        assert (await RP.today(ADMIN))["tickets"]["active"] == 0
        done = await R.fixed_by_us(tk["id"], R.FixIn(note="Plumber from the building fixed it"), me)
        assert done["status"] == "closed"
        tk2 = await P.raise_ticket(site_id=site["id"], title="AC not cooling", description="", category="ac", priority="urgent", file=None, me=me)
        asked = await R.ask_tezhelp(tk2["id"], me)
        assert asked["handler"] == "tezhelp"
        assert len((await T.list_tickets("active", None, ADMIN))["tickets"]) == 1
        with pytest.raises(HTTPException):
            await R.fixed_by_us(tk2["id"], R.FixIn(note="trying"), me)                      # TezHelp has it now
        # staff report -> office
        r = await T.raise_ticket(site_id=site["id"], title="Light is out", description="", category="electrical", priority="normal", file=None, user=staff)
        assert r["handler"] == "office"
        await d.users.update_one({"id": staff["id"]}, {"$set": {"partner.kind": "technician"}})
        t3 = (await d.b2b_tickets.find_one({"title": "Light is out"}))
        g = await R.give_to_staff(t3["id"], R.AssignIn(partner_id=staff["id"]), me)
        assert g["status"] == "assigned"
        p = await R.pulse(me)
        assert p["problem_counts"]["open"] == 2 and "attendance" in p and "checklists" in p
    asyncio.run(go())


def test_web_push_subscribe_and_send(monkeypatch):
    async def go():
        d, c, me, site, staff = await setup()
        k = await W.public_key()
        assert len(k["public_key"]) > 60
        assert (await W.public_key())["public_key"] == k["public_key"]
        with pytest.raises(HTTPException):
            await W.subscribe(W.SubIn(endpoint="http://x", keys={}), me)
        await W.subscribe(W.SubIn(endpoint="https://push.example/abc", keys={"p256dh": "k", "auth": "a"}), me)
        sent = []
        monkeypatch.setattr(W, "_send_one", lambda sub, payload, pem: sent.append(payload) or None)
        assert await W.send_web_push(me["id"], "Hi", "There", "/office") == 1 and "Hi" in sent[0]
        monkeypatch.setattr(W, "_send_one", lambda sub, payload, pem: 410)
        assert await W.send_web_push(me["id"], "Hi", "There") == 0
        assert (await W.status(me))["devices"] == 0                                     # dead browser forgotten
    asyncio.run(go())
