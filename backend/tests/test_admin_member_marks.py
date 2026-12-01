"""Admin lists tell members from regular customers apart (bookings and customers)."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "mm_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from mongomock_motor import AsyncMongoMockClient

import admin as AD


@pytest.mark.asyncio
async def test_mark_members_uses_flag_then_membership_dates():
    db = AsyncMongoMockClient()["mm_test"]
    AD.db = db
    await db.memberships.insert_one({"id": "m1", "user_id": "u1", "status": "active", "start_date": "2026-11-01", "end_date": "2026-12-01", "plan_snapshot": {"name": "Gold"}})
    rows = await AD.mark_members([
        {"id": "a", "user_id": "u1", "created_at": "2026-11-10T10:00:00Z"},   # old booking, inside membership dates
        {"id": "b", "user_id": "u1", "created_at": "2026-10-10T10:00:00Z"},   # before they joined
        {"id": "c", "user_id": "u2", "created_at": "2026-11-10T10:00:00Z"},   # never a member
        {"id": "d", "user_id": "u2", "created_at": "2026-11-10T10:00:00Z", "is_member": True},   # flag wins
        {"id": "e", "user_id": "u1", "created_at": "2026-11-10T10:00:00Z", "is_member": False},  # flag wins
    ])
    assert [r["member"] for r in rows] == [True, False, False, True, False]


@pytest.mark.asyncio
async def test_customers_filter_members_and_normal():
    db = AsyncMongoMockClient()["mm_test2"]
    AD.db = db
    for u in ("u1", "u2"):
        await db.users.insert_one({"id": u, "name": u, "mobile": "+91" + u[-1] * 10, "role": "customer", "status": "active", "created_at": "2026-01-01"})
    await db.memberships.insert_one({"id": "m1", "user_id": "u1", "status": "active", "plan_snapshot": {"name": "Premium"}})
    members = await AD.customers.__wrapped__(q="", status="", who="member", admin={}) if hasattr(AD.customers, "__wrapped__") else await AD.customers(q="", status="", who="member", admin={})
    normal = await AD.customers(q="", status="", who="normal", admin={})
    assert [u["id"] for u in members] == ["u1"] and members[0]["membership"]["plan"] == "Premium"
    assert [u["id"] for u in normal] == ["u2"]
