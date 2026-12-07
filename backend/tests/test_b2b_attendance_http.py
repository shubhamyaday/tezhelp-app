"""The check-in endpoints over real multipart HTTP, so the form parsing and the optional check-out photo are exercised too."""
import asyncio
import os
from datetime import date, datetime

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "atth_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from fastapi import FastAPI
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import b2b as B
import b2b_attendance as A
import core
import partners

MON = "2026-12-07"
clock = {"now": datetime(2026, 12, 7, 9, 5, tzinfo=core.IST)}


async def fake_store(file, owner, shape):
    return {"id": "f1", "url": "/api/files/f1"}


def test_check_in_and_out_over_http():
    d = AsyncMongoMockClient()["atth_test"]
    core.db = B.db = A.db = d
    A.store_image = fake_store
    A.ist_now = lambda: clock["now"]
    A.today_ist = lambda: date.fromisoformat(MON)
    me = {"id": "p0", "name": "Meena", "role": "partner"}
    asyncio.run(d.b2b_clients.insert_one({"id": "c1", "name": "Acme", "status": "active"}))
    asyncio.run(d.b2b_sites.insert_one({"id": "s1", "client_id": "c1", "name": "3rd floor", "status": "active", "lat": 28.495, "lng": 77.089,
                                        "shift": {"days": [0, 1, 2, 3, 4, 5], "start": "09:00", "end": "13:00"}, "staff": [{"partner_id": "p0", "role": "cleaner", "since": "2026-12-01T00:00:00"}]}))
    asyncio.run(d.users.insert_one({"id": "p0", "name": "Meena", "mobile": "9800000000", "role": "partner", "status": "active", "partner": {"type": "human"}}))
    app = FastAPI()
    app.include_router(A.attendance_router)
    app.dependency_overrides[partners.partner_only] = lambda: me
    c = TestClient(app)
    shifts = c.get("/api/partner/attendance/today").json()
    assert shifts[0]["state"] == "open"
    aid = shifts[0]["id"]
    r = c.post(f"/api/partner/attendance/{aid}/check-in", files={"file": ("s.jpg", b"x", "image/jpeg")}, data={"lat": "28.495", "lng": "77.089", "accuracy": "12"})
    assert r.status_code == 200 and r.json()["status"] == "checked_in" and r.json()["check_in"]["away_m"] <= 5
    assert c.post(f"/api/partner/attendance/{aid}/check-in", files={"file": ("s.jpg", b"x", "image/jpeg")}).status_code == 409
    clock["now"] = datetime(2026, 12, 7, 13, 0, tzinfo=core.IST)
    r = c.post(f"/api/partner/attendance/{aid}/check-out", data={"lat": "28.495", "lng": "77.089"})
    assert r.status_code == 200 and r.json()["status"] == "checked_out" and r.json()["minutes_worked"] == 235
