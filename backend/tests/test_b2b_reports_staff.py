import asyncio
import os
from datetime import date, datetime

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "rep_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import b2b as B
import b2b_attendance as A
import b2b_billing as BL
import b2b_checklist as CL
import b2b_reports as R
import b2b_staff as S
import b2b_tickets as T
import core

ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
NOW = datetime(2026, 12, 8, 18, 0, tzinfo=core.IST)


async def setup():
    d = AsyncMongoMockClient()["rep_test"]
    for m in (core, B, A, BL, CL, T, R, S):
        m.db = d
    for m in (A, BL, CL, T, R):
        m.ist_now = lambda: NOW
        m.today_ist = lambda: date(2026, 12, 8)
    await d.settings.insert_one({"id": "global", "business_gstin": "09ASUPY0435F1Z7"})
    await d.users.insert_one({"id": "p0", "name": "Meena", "mobile": "9800000000", "role": "partner", "status": "active", "partner": {"type": "human"}})
    await d.b2b_clients.insert_one({"id": "c1", "name": "Acme", "status": "active", "plan": "Standard", "monthly_fee": 10000})
    await d.b2b_sites.insert_one({"id": "s1", "client_id": "c1", "name": "Floor 3", "status": "active", "shift": {"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "13:00"},
                                  "staff": [{"partner_id": "p0", "role": "cleaner", "since": "2026-12-01T00:00:00"}],
                                  "checklist": [{"id": "k1", "title": "Sweep", "area": "", "days": [], "photo_required": False}]})
    return d


def test_today_and_monthly():
    async def go():
        d = await setup()
        t = await R.today(ADMIN)
        assert t["attendance"]["expected"] == 1 and t["attendance"]["missing"] == 1 and t["attention"][0]["partner_name"] == "Meena"
        assert t["checklists"]["total"] == 1 and t["to_bill"]["month"] == "2026-11" and t["to_bill"]["count"] == 1
        await d.b2b_attendance.update_one({"date": "2026-12-08"}, {"$set": {"status": "checked_out"}})
        await d.b2b_tickets.insert_one({"id": "t1", "ticket_no": "TK-1", "client_id": "c1", "site_id": "s1", "title": "Tap", "status": "open", "priority": "urgent", "created_at": "2026-12-08T09:00:00+05:30"})
        t = await R.today(ADMIN)
        assert t["attendance"]["done"] == 1 and t["tickets"]["overdue"] == 1 and t["urgent_tickets"][0]["overdue"] is True
        m = await R.monthly("2026-12", ADMIN)
        c = m["clients"][0]
        assert c["service_days"] == 6 and c["missed_days"] == 5 and c["checklist_total"] == 6 and c["tickets_raised"] == 1 and c["invoice"] is None
        with pytest.raises(HTTPException):
            await R.monthly("2027-02", ADMIN)
    asyncio.run(go())


def test_staff_crud():
    async def go():
        d = await setup()
        with pytest.raises(HTTPException):
            await S.staff_add(S.StaffIn(name="Ravi", mobile="9811111111"), ADMIN)                      # no PIN
        r = await S.staff_add(S.StaffIn(name="Ravi", mobile="9811111111", pin="4321", kind="technician"), ADMIN)
        assert r["kind"] == "technician" and r["status"] == "active"
        with pytest.raises(HTTPException) as e:
            await S.staff_add(S.StaffIn(name="Other", mobile="9811111111", pin="1111"), ADMIN)
        assert e.value.status_code == 409
        lst = await S.staff_list(ADMIN)
        assert [x["name"] for x in lst] == ["Meena", "Ravi"] and lst[0]["sites"] == [{"site": "Floor 3", "role": "cleaner"}]
        assert "pin_hash" not in str(lst)
        out = await S.staff_edit(r["id"], S.StaffIn(name="Ravi K", mobile="9811111111", pin="9999", active=False), ADMIN)
        u = await d.users.find_one({"id": r["id"]})
        assert out["status"] == "inactive" and u["session_version"] == 1 and core.check_pin("9999", u["pin_hash"])
    asyncio.run(go())
