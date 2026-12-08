"""Site QR: only rostered staff can use it, selfie optional, rotating kills the old code, PDF prints."""
import asyncio
import os
from datetime import date, datetime

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "qr_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import b2b as B
import b2b_attendance as A
import b2b_qr as Q
import core

ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
ME = {"id": "p0", "name": "Meena", "role": "partner"}
OTHER = {"id": "p9", "name": "Stranger", "role": "partner"}
clock = {"now": datetime(2026, 12, 8, 9, 5, tzinfo=core.IST)}


async def setup():
    d = AsyncMongoMockClient()["qr_test"]
    for m in (core, B, A, Q):
        m.db = d
    for m in (A, Q):
        m.ist_now = lambda: clock["now"]
    for m in (A, Q, core):
        m.today_ist = lambda: date(2026, 12, 8)
    clock["now"] = datetime(2026, 12, 8, 9, 5, tzinfo=core.IST)
    await d.users.insert_one({"id": "p0", "name": "Meena", "mobile": "9800000000", "role": "partner", "status": "active", "partner": {}})
    await d.users.insert_one({"id": "p9", "name": "Stranger", "mobile": "9800000009", "role": "partner", "status": "active", "partner": {}})
    await d.b2b_clients.insert_one({"id": "c1", "name": "Acme", "status": "active"})
    await d.b2b_sites.insert_one({"id": "s1", "client_id": "c1", "name": "Floor 3", "status": "active", "address": "Cyber City", "lat": 28.495, "lng": 77.089,
                                  "shift": {"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "13:00"}, "staff": [{"partner_id": "p0", "role": "cleaner", "since": "2026-12-01T00:00:00"}]})
    return d


def run(c):
    return asyncio.run(c)


def test_token_is_stable_and_rotates():
    async def go():
        d = await setup()
        a = await Q.get_qr("s1", ADMIN)
        assert a["url"].startswith("https://app.tezhelp.com/c/") and len(a["rows"]) == len(a["rows"][0])
        assert (await Q.get_qr("s1", ADMIN))["url"] == a["url"]
        b = await Q.rotate_qr("s1", ADMIN)
        assert b["url"] != a["url"] and b["rotated_at"]
        old = a["url"].rsplit("/", 1)[1]
        with pytest.raises(HTTPException) as e:
            await Q.scan(old, ME)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException):
            await Q.get_qr("nope", ADMIN)
    run(go())


def test_scan_check_in_and_out_without_selfie():
    async def go():
        d = await setup()
        token = (await Q.get_qr("s1", ADMIN))["url"].rsplit("/", 1)[1]
        s = await Q.scan(token, ME)
        assert s["site_name"] == "Floor 3" and s["shift"]["state"] == "open"
        r = await Q.scan_in(token, None, 28.4951, 77.0891, 12.0, ME)
        assert r["status"] == "checked_in" and r["check_in"]["method"] == "qr" and r["check_in"]["photo_url"] == "" and r["flags"] == []
        with pytest.raises(HTTPException) as e:
            await Q.scan_in(token, None, None, None, None, ME)
        assert e.value.status_code == 409
        clock["now"] = datetime(2026, 12, 8, 13, 0, tzinfo=core.IST)
        out = await Q.scan_out(token, None, None, ME)
        assert out["status"] == "checked_out" and out["check_out"]["method"] == "qr"
        hist = (await d.b2b_attendance.find_one({"partner_id": "p0"}))["history"]
        assert [h["event"] for h in hist] == ["checked in by scanning the site QR code", "checked out by scanning the site QR code"]
    run(go())


def test_not_rostered_far_away_and_bare_scan_are_handled():
    async def go():
        d = await setup()
        token = (await Q.get_qr("s1", ADMIN))["url"].rsplit("/", 1)[1]
        s = await Q.scan(token, OTHER)
        assert s["shift"] is None and "not on the roster" in s["message"]
        with pytest.raises(HTTPException) as e:
            await Q.scan_in(token, None, None, None, None, OTHER)
        assert e.value.status_code == 403
        r = await Q.scan_in(token, None, 28.60, 77.20, 30.0, ME)                                     # far from the site
        assert r["flags"] and "from site" in r["flags"][0]
        await d.b2b_sites.update_one({"id": "s1"}, {"$set": {"status": "paused"}})
        with pytest.raises(HTTPException):
            await Q.scan(token, ME)
    run(go())


def test_bare_qr_with_no_selfie_or_location_is_flagged():
    async def go():
        d = await setup()
        token = (await Q.get_qr("s1", ADMIN))["url"].rsplit("/", 1)[1]
        r = await Q.scan_in(token, None, None, None, None, ME)
        assert "QR scan only, no selfie or location" in r["flags"]
    run(go())


def test_pdf_prints_and_site_edit_keeps_token():
    async def go():
        d = await setup()
        t1 = (await Q.get_qr("s1", ADMIN))["url"]
        pdf = await Q.qr_pdf("s1", ADMIN)
        assert pdf.body[:4] == b"%PDF" and pdf.media_type == "application/pdf"
        await B.update_site("s1", B.SiteIn(name="Floor 3", address="Cyber City, Gurgaon", city="Gurgaon", shift=B.Shift(days=[0, 1, 2], start="09:00", end="14:00")), ADMIN)
        assert (await Q.get_qr("s1", ADMIN))["url"] == t1
    run(go())
