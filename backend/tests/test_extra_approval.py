"""An extra-work request must reach the customer: it shows on Home with what and how much, and the notification is never dropped by their settings."""
import asyncio
import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "xa_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from mongomock_motor import AsyncMongoMockClient

import core
import features as FX
import my_activity as MA


def test_pending_extra_shows_on_home_with_what_and_how_much():
    async def go():
        d = AsyncMongoMockClient()["xa_test"]
        core.db = MA.db = FX.db = d
        await d.bookings.insert_one({"id": "b1", "user_id": "u1", "service_name": "Bathroom Care", "slot": "10:00", "date": core.today_ist().isoformat(), "status": "in_progress", "progress": "started", "code": "A", "assigned_to": "p"})
        await d.booking_extras.insert_one({"id": "x1", "booking_id": "b1", "user_id": "u1", "status": "pending_customer", "lines": [{"name": "Tile grouting"}], "total": 590.0, "partner_name": "Ravi Kumar"})
        await d.booking_extras.insert_one({"id": "x2", "booking_id": "b1", "user_id": "u1", "status": "paid", "lines": [{"name": "Done"}], "total": 100.0, "partner_name": "Ravi Kumar"})
        a = (await MA.build({"id": "u1", "name": "A", "role": "customer"}))["approvals"]
        assert len(a) == 1 and a[0]["kind"] == "extra" and a[0]["href"] == "/bookings/b1"
        assert "Ravi suggests Tile grouting" in a[0]["text"] and "₹590" in a[0]["text"] and "incl. GST" in a[0]["text"] and a[0]["amount"] == 590.0
    asyncio.run(go())


def test_approval_notification_ignores_the_booking_updates_setting_but_ordinary_ones_do_not():
    async def go():
        d = AsyncMongoMockClient()["xa_test"]
        core.db = d
        await d.users.insert_one({"id": "u1", "notif_prefs": {"bookings": False, "push": False}})
        await core.notify("u1", "booking_update", "Extra work needs your approval", "x", "/bookings/b1", must_see=True)
        await core.notify("u1", "booking_update", "Your partner is on the way", "y", "/bookings/b1")
        titles = [n["title"] async for n in d.notifications.find({"user_id": "u1"})]
        assert titles == ["Extra work needs your approval"]
    asyncio.run(go())
