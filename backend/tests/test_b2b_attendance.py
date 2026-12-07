"""Shifts come from the roster, check-in needs a photo and the right time, location raises flags but never blocks, and the month adds up."""
import asyncio
import os
from datetime import datetime

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "att_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import b2b as B
import b2b_attendance as A
import core
from datetime import date

ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
MON = "2026-12-07"          # a Monday
SUN = "2026-12-06"


class Upload:
    filename = "selfie.jpg"


async def fake_store(file, owner, shape):
    return {"id": "f1", "url": "/api/files/f1"}


def at(hh, mm=0, d=MON):
    y, m, dd = (int(x) for x in d.split("-"))
    return datetime(y, m, dd, hh, mm, tzinfo=core.IST)


async def setup(clock):
    d = AsyncMongoMockClient()["att_test"]
    core.db = B.db = A.db = d
    A.store_image = fake_store
    A.ist_now = lambda: clock["now"]
    A.today_ist = lambda: date.fromisoformat(MON)
    await d.users.insert_one({"id": "p0", "name": "Meena", "mobile": "9800000000", "role": "partner", "status": "active", "partner": {"type": "human", "leave_dates": []}})
    await d.users.insert_one({"id": "p1", "name": "Ravi", "mobile": "9800000001", "role": "partner", "status": "active", "partner": {"type": "human", "leave_dates": [MON]}})
    await d.b2b_clients.insert_one({"id": "c1", "name": "Acme", "status": "active"})
    await d.b2b_sites.insert_one({"id": "s1", "client_id": "c1", "name": "3rd floor", "status": "active", "lat": 28.4950, "lng": 77.0890,
                                  "shift": {"days": [0, 1, 2, 3, 4, 5], "start": "09:00", "end": "13:00"},
                                  "staff": [{"partner_id": "p0", "role": "cleaner", "since": "2026-12-01T00:00:00"}, {"partner_id": "p1", "role": "supervisor", "since": "2026-12-01T00:00:00"},
                                            {"partner_id": "p2", "role": "cleaner", "since": "2026-12-20T00:00:00"}]})
    return d


def run(coro):
    return asyncio.run(coro)


def test_shifts_follow_the_roster_and_are_not_duplicated():
    async def go():
        d = await setup({"now": at(8)})
        await A.ensure_day(MON)
        await A.ensure_day(MON)
        rows = await d.b2b_attendance.find({"date": MON}).to_list(10)
        assert sorted((r["partner_id"], r["status"]) for r in rows) == [("p0", "scheduled"), ("p1", "leave")]   # p2 joins later; p1 on leave
        await A.ensure_day(SUN)
        assert await d.b2b_attendance.count_documents({"date": SUN}) == 0                                     # not a working day
    run(go())


def test_check_in_and_out_rules_and_flags():
    async def go():
        clock = {"now": at(7)}
        d = await setup(clock)
        shifts = await A.my_today({"id": "p0", "name": "Meena", "role": "partner"})
        aid = shifts[0]["id"]
        assert shifts[0]["state"] == "upcoming"
        me = {"id": "p0", "name": "Meena", "role": "partner"}
        with pytest.raises(HTTPException) as e:
            await A.check_in(aid, Upload(), 28.495, 77.089, 10, me)
        assert e.value.status_code == 400 and "Too early" in e.value.detail
        with pytest.raises(HTTPException) as e:
            await A.check_in(aid, Upload(), 28.495, 77.089, 10, {"id": "p1", "name": "Ravi", "role": "partner"})
        assert e.value.status_code == 404                                                              # someone else's shift
        clock["now"] = at(9, 30)                                                                       # 30 min late, and 2 km away
        r = await A.check_in(aid, Upload(), 28.5130, 77.0890, 20, me)
        assert r["status"] == "checked_in" and r["late_minutes"] == 30 and r["state"] == "in"
        assert "30 min late" in r["flags"] and any("m from site" in f for f in r["flags"])
        with pytest.raises(HTTPException) as e:
            await A.check_in(aid, Upload(), 28.495, 77.089, 10, me)
        assert e.value.status_code == 409
        clock["now"] = at(11)                                                                          # leaves two hours early
        r = await A.check_out(aid, None, None, None, me)
        assert r["status"] == "checked_out" and r["minutes_worked"] == 90 and any("early" in f for f in r["flags"])
        with pytest.raises(HTTPException):
            await A.check_out(aid, None, None, None, me)
    run(go())


def test_no_location_flags_but_does_not_block_and_late_window_closes():
    async def go():
        clock = {"now": at(9)}
        d = await setup(clock)
        me = {"id": "p0", "name": "Meena", "role": "partner"}
        aid = (await A.my_today(me))[0]["id"]
        r = await A.check_in(aid, Upload(), None, None, None, me)
        assert "no location" in r["flags"] and r["late_minutes"] == 0
        await d.b2b_attendance.update_one({"id": aid}, {"$set": {"status": "scheduled", "check_in": None}})
        clock["now"] = at(13, 5)
        with pytest.raises(HTTPException) as e:
            await A.check_in(aid, Upload(), None, None, None, me)
        assert "ended" in e.value.detail
        board = await A.board(MON, None, ADMIN)
        row = next(x for x in board["rows"] if x["partner_id"] == "p0")
        assert row["state"] == "no_show" and board["counts"]["missing"] == 1 and board["counts"]["leave"] == 1 and board["counts"]["expected"] == 1
    run(go())


def test_admin_marks_cover_and_month_summary():
    async def go():
        clock = {"now": at(14)}
        d = await setup(clock)
        board = await A.board(MON, None, ADMIN)
        aid = next(x for x in board["rows"] if x["partner_id"] == "p0")["id"]
        with pytest.raises(HTTPException):
            await A.mark(aid, A.MarkIn(status="absent"), ADMIN)                                          # needs a reason
        r = await A.mark(aid, A.MarkIn(status="present", note="Selfie failed, supervisor confirmed"), ADMIN)
        assert r["state"] == "done" and r["minutes_worked"] == 240 and "marked by office" in r["flags"]
        await d.users.insert_one({"id": "p9", "name": "Kiran", "mobile": "9800000009", "role": "partner", "status": "active", "partner": {"type": "human", "leave_dates": []}})
        c = await A.add_cover(A.CoverIn(site_id="s1", date=MON, partner_id="p9", covering="Ravi"), ADMIN)
        assert c["cover"] and c["state"] == "no_show"
        with pytest.raises(HTTPException) as e:
            await A.add_cover(A.CoverIn(site_id="s1", date=MON, partner_id="p9"), ADMIN)
        assert e.value.status_code == 409
        with pytest.raises(HTTPException):
            await A.add_cover(A.CoverIn(site_id="s1", date=MON, partner_id="p1"), ADMIN)                # on leave
        m = await A.month_summary("2026-12", ADMIN)
        acme = m["clients"][0]
        assert acme["client_name"] == "Acme" and acme["verified"] >= 1 and acme["cover_shifts"] == 1 and acme["no_show"] >= 1
        assert (await A.month_summary("2027-03", ADMIN))["clients"] == []
        with pytest.raises(HTTPException):
            await A.board("2020-01-01", None, ADMIN)
    run(go())
