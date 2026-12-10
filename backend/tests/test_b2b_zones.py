import asyncio
import json
import os
from datetime import date, datetime, timedelta

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "zones_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from starlette.requests import Request

import auth_routes as AU
import b2b as B
import b2b_attendance as A
import b2b_checklist as CL
import b2b_portal as P
import b2b_qr as Q
import b2b_zones as Z
import core

T0 = datetime(2026, 12, 8, 9, 5, tzinfo=core.IST)
clock = {"now": T0}


class F:
    filename = "p.jpg"


async def fake_store(file, owner, shape):
    return {"id": "f", "url": f"/files/{owner['id']}-{id(file) % 1000}.jpg"}


def req():
    return Request({"type": "http", "headers": [], "client": ("1.2.3.4", 1), "method": "POST", "path": "/"})


async def setup():
    d = AsyncMongoMockClient()["zones_test"]
    for m in (core, AU, B, A, CL, P, Q, Z):
        m.db = d
    for m in (A, CL, P, Z):
        m.ist_now = lambda: clock["now"]
    for m in (A, CL, P, Z, Q):
        m.today_ist = lambda: date(2026, 12, 8)
    Z.store_image = fake_store
    core._hits.clear()
    CL.store_image = fake_store
    clock["now"] = T0
    await P.signup(P.SignupIn(company="Acme", contact_name="Rita Shah", mobile="9811111111", pin="4321"), req())
    c = await d.b2b_clients.find_one({"name": "Acme"})
    u = await d.users.find_one({"role": "client"}, {"_id": 0})
    me = await P.client_only({**u})
    site = await P.add_site(B.SiteIn(name="Floor 3", address="Cyber Hub, Gurgaon", shift=B.Shift(days=[0, 1, 2, 3, 4], start="09:00", end="13:00")), me)
    st = await P.add_staff(P.OfficeStaffIn(name="Meena", mobile="9833333333", pin="1111"), me)
    await P.assign(site["id"], P.AssignIn(partner_id=st["id"]), me)
    await d.b2b_sites.update_one({"id": site["id"]}, {"$set": {"staff.0.since": "2026-12-01T00:00:00"}})
    staff = await d.users.find_one({"id": st["id"]}, {"_id": 0, "pin_hash": 0})
    await A.ensure_day("2026-12-08", partner_id=staff["id"])
    return d, c, me, site, staff


def test_free_plan_numbering():
    async def go():
        d, c, *_ = await setup()
        assert c["plan"] == "Free" and c["free_seq"] == 1
    asyncio.run(go())


def test_washroom_and_supply_flow():
    async def go():
        d, c, me, site, staff = await setup()
        wz = await Z.add_zone(site["id"], Z.ZoneIn(kind="washroom", name="Ground washroom"), me)
        sz = await Z.add_zone(site["id"], Z.ZoneIn(kind="supply", name="Pantry store"), me)
        assert "qr_token" not in wz
        wt = (await d.b2b_zones.find_one({"id": wz["id"]}))["qr_token"]
        st = (await d.b2b_zones.find_one({"id": sz["id"]}))["qr_token"]
        # must be checked in first
        info = await Z.zone_scan(wt, staff)
        assert "Check in" in info["message"]
        with pytest.raises(HTTPException):
            await Z.zone_start(wt, selfie=F(), before=F(), user=staff)
        r = (await d.b2b_attendance.find_one({"partner_id": staff["id"]}))
        await A.do_check_in(r, staff, None, None, None, None, method="qr")
        # washroom needs selfie and before photo
        with pytest.raises(HTTPException):
            await Z.zone_start(wt, selfie=None, before=F(), user=staff)
        with pytest.raises(HTTPException):
            await Z.zone_start(wt, selfie=F(), before=None, user=staff)
        v = await Z.zone_start(wt, selfie=F(), before=F(), user=staff)
        assert v["status"] == "in_progress" and v["started_at"]
        with pytest.raises(HTTPException):
            await Z.zone_start(wt, selfie=F(), before=F(), user=staff)       # already started
        with pytest.raises(HTTPException):
            await Z.zone_finish(wt, after=None, items="[]", note="", user=staff)
        clock["now"] = T0 + timedelta(minutes=18)
        v = await Z.zone_finish(wt, after=F(), items="[]", note="", user=staff)
        assert v["status"] == "done" and v["minutes"] == 18
        # supply: needs items
        s = await Z.zone_start(st, selfie=None, before=F(), user=staff)
        with pytest.raises(HTTPException):
            await Z.zone_finish(st, after=F(), items="[]", note="", user=staff)
        with pytest.raises(HTTPException):
            await Z.zone_finish(st, after=F(), items=json.dumps([{"item": "Handwash", "unit": "bogus", "qty": 2}]), note="", user=staff)
        done = await Z.zone_finish(st, after=F(), items=json.dumps([{"item": "Handwash", "unit": "bottles", "qty": 3}, {"item": "Toilet tissue", "unit": "rolls", "qty": 12}]), note="", user=staff)
        assert len(done["items"]) == 2 and done["status"] == "done"
        out = await Z.visits(None, me)
        assert out["washroom"] == 1 and out["supply"] == 1 and out["in_progress"] == 0
        # another office's staff and zones are separate
        with pytest.raises(HTTPException):
            await Z.zone_scan("nope", staff)
        qr = await Z.zone_qr(wz["id"], me)
        assert qr["url"].endswith(wt) and "/z/" in qr["url"]
        pdf = await Z.zone_pdf(wz["id"], me)
        assert pdf.body[:4] == b"%PDF"
        await Z.remove_zone(wz["id"], me)
        with pytest.raises(HTTPException):
            await Z.zone_scan(wt, staff)
    asyncio.run(go())


def test_custom_supplies_and_site_qr():
    async def go():
        d, c, me, site, staff = await setup()
        await Z.save_supplies(Z.SupplyIn(items=[{"item": "Coffee pods", "unit": "boxes"}, {"item": "Bad", "unit": "zzz"}]), me)
        me = await P.client_only({**(await d.users.find_one({"role": "client"}, {"_id": 0}))})
        s = await Z.supplies(me)
        assert any(i["item"] == "Coffee pods" for i in s["items"]) and len(s["custom"]) == 1
        q = await Z.site_qr(site["id"], me)
        assert "/c/" in q["url"]
        assert (await Z.site_qr_pdf(site["id"], me)).body[:4] == b"%PDF"
    asyncio.run(go())


def test_checklist_item_timing():
    async def go():
        d, c, me, site, staff = await setup()
        r = await d.b2b_attendance.find_one({"partner_id": staff["id"]})
        await A.do_check_in(r, staff, None, None, None, None, method="qr")
        runs = await CL.my_checklists(staff)
        run = runs[0]
        a, b = run["items"][0]["task_id"], run["items"][1]["task_id"]
        clock["now"] = T0 + timedelta(minutes=20)
        x = await CL.tick(run["id"], a, done=True, note="", file=None, user=staff)
        it = next(i for i in x["items"] if i["task_id"] == a)
        assert it["minutes"] == 20 and it["started_at"]
        clock["now"] = T0 + timedelta(minutes=35)
        x = await CL.tick(run["id"], b, done=True, note="", file=None, user=staff)
        assert next(i for i in x["items"] if i["task_id"] == b)["minutes"] == 15
    asyncio.run(go())
