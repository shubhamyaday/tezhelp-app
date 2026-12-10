"""Late alerts go out once per shift; the 1st-of-month invoice reminder goes out once per month."""
import asyncio
import os
from datetime import date, datetime

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "al_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from mongomock_motor import AsyncMongoMockClient

import b2b as B
import b2b_alerts as AL
import b2b_attendance as A
import b2b_billing as BL
import b2b_reports as R
import b2b_replace as RR
import core


def at(h, m, d=(2026, 12, 8)):
    return datetime(*d, h, m, tzinfo=core.IST)


async def setup(staff=1):
    d = AsyncMongoMockClient()["al_test"]
    for m in (core, B, A, AL, R, RR, BL):
        m.db = d
    await d.users.insert_one({"id": "a1", "name": "Admin", "mobile": "9999999999", "role": "admin", "status": "active"})
    await d.users.insert_one({"id": "a2", "name": "Boss", "mobile": "9999999998", "role": "admin", "status": "active"})
    members = []
    for i in range(staff):
        await d.users.insert_one({"id": f"p{i}", "name": f"Staff{i}", "mobile": f"98000000{i:02d}", "role": "partner", "status": "active", "partner": {}})
        members.append({"partner_id": f"p{i}", "role": "cleaner", "since": "2026-12-01T00:00:00"})
    await d.b2b_clients.insert_one({"id": "c1", "name": "Acme", "status": "active", "monthly_fee": 10000})
    await d.b2b_sites.insert_one({"id": "s1", "client_id": "c1", "name": "Floor 3", "status": "active", "shift": {"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "13:00"}, "staff": members})
    return d


def run(c):
    return asyncio.run(c)


def test_nudge_then_alert_once():
    async def go():
        d = await setup()
        assert await AL.check_shifts(at(9, 5)) == {"nudged": 0, "alerted": 0}                    # too early
        r = await AL.check_shifts(at(9, 11))
        assert r == {"nudged": 1, "alerted": 0}
        assert await d.notifications.count_documents({"user_id": "p0"}) == 1
        r = await AL.check_shifts(at(9, 16))
        assert r == {"nudged": 0, "alerted": 1}
        assert await d.notifications.count_documents({"type": "b2b_alert"}) == 2                  # both admins
        again = await AL.check_shifts(at(9, 40))
        assert again == {"nudged": 0, "alerted": 0}                                               # nothing repeats
        assert await d.notifications.count_documents({"type": "b2b_alert"}) == 2
    run(go())


def test_checked_in_and_old_shifts_are_left_alone():
    async def go():
        d = await setup()
        await A.ensure_day("2026-12-08")
        await d.b2b_attendance.update_one({"date": "2026-12-08"}, {"$set": {"status": "checked_in"}})
        assert await AL.check_shifts(at(9, 30)) == {"nudged": 0, "alerted": 0}
        d2 = await setup()
        assert await AL.check_shifts(at(15, 30)) == {"nudged": 0, "alerted": 0}                  # shift ended over 2 hours ago
        d3 = await setup()
        r = await AL.check_shifts(at(12, 0))
        assert r["alerted"] == 1                                                                  # still running: worth knowing
    run(go())


def test_many_missing_become_one_summary():
    async def go():
        d = await setup(staff=5)
        r = await AL.check_shifts(at(9, 20))
        assert r == {"nudged": 5, "alerted": 5}
        rows = await d.notifications.find({"type": "b2b_alert", "user_id": "a1"}).to_list(10)
        assert len(rows) == 1 and rows[0]["title"] == "5 staff have not checked in"
    run(go())


def test_invoice_reminder_first_of_month_once():
    async def go():
        d = await setup()
        assert await AL.invoice_reminder(at(10, 0, (2026, 12, 8))) is False                       # not the 1st
        assert await AL.invoice_reminder(at(8, 0, (2026, 12, 1))) is False                        # before 9 AM
        assert await AL.invoice_reminder(at(9, 5, (2026, 12, 1))) is True
        assert await AL.invoice_reminder(at(15, 0, (2026, 12, 1))) is True                        # runs again, but dedupe stops a second message
        rows = await d.notifications.find({"type": "b2b_alert", "user_id": "a1"}).to_list(10)
        assert len(rows) == 1 and "November 2026" in rows[0]["title"] and "1 client not yet invoiced" in rows[0]["body"]
        d2 = await setup()
        await d2.b2b_clients.update_one({"id": "c1"}, {"$set": {"monthly_fee": 0}})
        assert await AL.invoice_reminder(at(9, 5, (2026, 12, 1))) is False                        # nothing to bill, no noise
    run(go())


def test_alert_feed_and_read():
    async def go():
        d = await setup()
        await AL.check_shifts(at(9, 20))
        feed = await AL.my_alerts({"id": "a1", "role": "admin"})
        assert feed["unread"] == 1 and feed["alerts"][0]["title"] == "Staff0 has not checked in"
        await AL.read_alerts({"id": "a1", "role": "admin"})
        assert (await AL.my_alerts({"id": "a1", "role": "admin"}))["unread"] == 0
    run(go())
