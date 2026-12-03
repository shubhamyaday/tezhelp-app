"""Repeat bookings: first visit as usual, later visits proposed (never blindly booked)."""
from __future__ import annotations

import os
from datetime import timedelta

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "series_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import httpx
import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import core as C
import booking_series as BS

U1, U2 = "u-1", "u-2"


def tok(uid):
    return {"Authorization": "Bearer " + C.make_token({"sub": uid, "purpose": "session", "sv": 0}, 60)}


@pytest_asyncio.fixture
async def env(monkeypatch):
    import server
    import push
    db = AsyncMongoMockClient()["series_test"]
    C.db = db
    server.db = db
    ts = C.now_iso()
    for u in (U1, U2):
        await db.users.insert_one({"id": u, "name": u, "mobile": "+91" + u[-1] * 10, "role": "customer", "status": "active", "session_version": 0, "created_at": ts})
        await db.households.insert_one({"id": "h" + u, "user_id": u, "name": "Home", "flat": "1", "society": "S", "locality": "L", "city": "Gurugram", "pincode": "122001",
                                        "bathrooms": 1, "created_at": ts})
    await db.services.insert_many([{"id": "svc", "name": "Bathroom Care", "category": "Bathroom", "price": 0, "gst_rate": 0, "duration_mins": 60, "active": True, "min_units": 1, "max_units": 5},
                                   {"id": "svc-once", "name": "Deep Clean", "category": "Deep", "price": 0, "gst_rate": 0, "duration_mins": 60, "active": True, "allow_repeat": False}])
    await db.settings.insert_one({"id": "global", "platform_fee": 0})
    env = type("E", (), {})()
    env.free = {}

    async def avail(service, days=None, member=False):
        return [{"date": d, "slots": [{"time": t, "remaining": 1} for t in ts_]} for d, ts_ in env.free.items()]
    monkeypatch.setattr(C, "availability", avail)

    async def no_push(*a, **k):
        return None
    monkeypatch.setattr(push, "send_push", no_push)
    env.db, env.server = db, server
    env.c = httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t")
    yield env
    await env.c.aclose()


def TOMORROW():
    return C.today_ist() + timedelta(days=1)


def day(n):
    return (C.today_ist() + timedelta(days=n)).isoformat()


async def book(env, user=U1, freq="once", svc="svc", d=None, slot="10:00", **extra):
    d = d or day(2)
    env.free.setdefault(d, ["10:00", "12:00"])
    return await env.c.post("/api/bookings", headers=tok(user), json={"service_id": svc, "household_id": "h" + user, "date": d, "slot": slot, "frequency": freq,
                                                                      "idempotency_key": C.uid().replace("-", ""), **extra})


@pytest.mark.asyncio
async def test_quote_explains_the_repeat_and_default_is_once(env):
    env.free[day(2)] = ["10:00"]
    q = await env.c.post("/api/bookings/quote", headers=tok(U1), json={"service_id": "svc", "household_id": "h" + U1, "frequency": "weekly"})
    assert q.status_code == 200 and q.json()["recurring"]["visits_per_month"] == 4 and "per visit" in q.json()["recurring"]["note"]
    assert (await env.c.post("/api/bookings/quote", headers=tok(U1), json={"service_id": "svc", "household_id": "h" + U1})).json()["recurring"] is None
    bi = await env.c.post("/api/bookings/quote", headers=tok(U1), json={"service_id": "svc", "household_id": "h" + U1, "frequency": "biweekly"})
    assert bi.json()["recurring"]["visits_per_month"] == 2
    assert (await env.c.post("/api/bookings/quote", headers=tok(U1), json={"service_id": "svc", "household_id": "h" + U1, "frequency": "daily"})).status_code == 422


@pytest.mark.asyncio
async def test_services_can_opt_out_of_repeating(env):
    r = await env.c.post("/api/bookings/quote", headers=tok(U1), json={"service_id": "svc-once", "household_id": "h" + U1, "frequency": "weekly"})
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_weekly_booking_books_only_the_first_visit_and_creates_a_series(env):
    r = await book(env, freq="weekly")
    assert r.status_code == 200, r.text
    b = r.json()["booking"]
    assert b["status"] == "confirmed" and b["frequency"] == "weekly"
    assert await env.db.bookings.count_documents({}) == 1                       # later visits are NOT created up front
    s = await env.db.booking_series.find_one({})
    assert s["status"] == "active" and s["interval_days"] == 7 and s["last_date"] == b["date"] and s["first_booking_id"] == b["id"]


@pytest.mark.asyncio
async def test_once_creates_no_series(env):
    await book(env)
    assert await env.db.booking_series.count_documents({}) == 0


@pytest.mark.asyncio
async def test_next_visit_is_proposed_in_the_lead_window_not_booked(env):
    await book(env, freq="weekly", d=day(1))
    assert await BS.propose_series_visits(C.today_ist()) == 0                               # 8 days out: too early to bother the customer
    nxt = day(8)
    env.free[nxt] = ["12:00", "10:00"]
    assert await BS.propose_series_visits(TOMORROW()) == 1
    t = await env.db.home_visit_tasks.find_one({"kind": "series_visit"})
    assert t["status"] == "proposed" and t["date"] == nxt and t["slot"] == "10:00"         # same time as the first visit
    assert t["book_link"].startswith("/booking/svc?series=") and f"date={nxt}" in t["book_link"]
    assert await env.db.bookings.count_documents({}) == 1                                   # still only the first booking
    assert await BS.propose_series_visits(TOMORROW()) == 0                                  # no duplicate proposal


@pytest.mark.asyncio
async def test_far_future_visits_are_not_proposed_yet(env):
    await book(env, freq="biweekly", d=day(2))
    env.free[day(16)] = ["10:00"]
    assert await BS.propose_series_visits(C.today_ist()) == 0


@pytest.mark.asyncio
async def test_no_free_slot_becomes_a_scheduling_task(env):
    await book(env, freq="weekly", d=day(1))
    assert await BS.propose_series_visits(TOMORROW()) == 1
    t = await env.db.home_visit_tasks.find_one({"kind": "series_visit"})
    assert t["status"] == "needs_scheduling" and t["book_link"] is None and await env.db.bookings.count_documents({}) == 1


@pytest.mark.asyncio
async def test_booking_a_proposed_visit_advances_the_series(env):
    r = await book(env, freq="weekly", d=day(1))
    sid = r.json()["booking"]["series_id"]
    nxt = day(8)
    env.free[nxt] = ["10:00"]
    await BS.propose_series_visits(TOMORROW())
    r2 = await book(env, d=nxt, series_id=sid)
    assert r2.status_code == 200 and r2.json()["booking"]["series_id"] == sid
    s = await env.db.booking_series.find_one({"id": sid})
    assert s["last_date"] == nxt
    assert (await env.db.home_visit_tasks.find_one({"series_id": sid}))["status"] == "booked"
    assert (await book(env, U2, d=nxt, series_id=sid)).status_code == 404                  # someone else's series cannot be used


@pytest.mark.asyncio
async def test_skip_and_stop(env):
    r = await book(env, freq="weekly", d=day(1))
    sid = r.json()["booking"]["series_id"]
    await BS.skip_occurrence(sid)
    assert (await env.db.booking_series.find_one({"id": sid}))["last_date"] == day(8)
    assert (await env.c.post(f"/api/bookings/series/{sid}/stop", headers=tok(U2))).status_code == 404
    assert (await env.c.post(f"/api/bookings/series/{sid}/stop", headers=tok(U1))).status_code == 200
    env.free[day(15)] = ["10:00"]
    assert await BS.propose_series_visits(C.today_ist() + timedelta(days=9)) == 0           # stopped series never proposes


@pytest.mark.asyncio
async def test_series_dies_if_the_first_visit_never_happened(env):
    r = await book(env, freq="weekly", d=day(1))
    await env.db.bookings.update_one({"id": r.json()["booking"]["id"]}, {"$set": {"status": "cancelled"}})
    env.free[day(8)] = ["10:00"]
    assert await BS.propose_series_visits(C.today_ist()) == 0
    assert (await env.db.booking_series.find_one({}))["status"] == "stopped"
