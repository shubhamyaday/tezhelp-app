"""Launch switches: Tez AI and the vendor marketplace are off by default, gated by path, and never block normal bookings."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "fx_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

import core as C
import features as FX

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def env():
    d = AsyncMongoMockClient()["fx_test"]
    C.db = FX.db = d
    FX._cache["at"] = 0.0
    app = FastAPI()
    app.add_middleware(FX.FeatureGate)
    app.include_router(FX.features_router)
    for p in ("/api/te/requests", "/api/vendor/leads", "/api/bookings", "/api/admin/ops/summary", "/api/partner/jobs", "/api/admin/partners/x/ban", "/api/membership/included"):
        app.add_api_route(p, lambda: {"ok": True}, methods=["GET"])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c, d


async def test_everything_is_off_by_default_and_normal_routes_still_work(env):
    c, _ = env
    assert (await c.get("/api/config/features")).json() == {"tez_ai": False, "vendor_marketplace": False, "home_profile": False}
    for p in ("/api/te/requests", "/api/vendor/leads", "/api/admin/ops/summary"):
        assert (await c.get(p)).status_code == 404, p
    for p in ("/api/bookings", "/api/partner/jobs", "/api/admin/partners/x/ban", "/api/membership/included"):
        assert (await c.get(p)).status_code == 200, p


async def test_turning_tez_on_does_not_open_vendor_routes_and_vendor_needs_tez(env):
    c, d = env
    await d.settings.insert_one({"id": "global", "features": {"tez_ai": True, "vendor_marketplace": False}})
    FX._cache["at"] = 0.0
    assert (await c.get("/api/te/requests")).status_code == 200 and (await c.get("/api/vendor/leads")).status_code == 404
    await d.settings.update_one({"id": "global"}, {"$set": {"features": {"tez_ai": False, "vendor_marketplace": True}}})
    FX._cache["at"] = 0.0
    assert (await c.get("/api/config/features")).json() == {"tez_ai": False, "vendor_marketplace": False, "home_profile": False}   # vendor jobs can't run without Tez


def test_ownership_table():
    assert FX.owner_of("/api/te/chat") == "tez_ai" and FX.owner_of("/api/admin/te/queue") == "tez_ai"
    assert FX.owner_of("/api/vendor/leads/1") == "vendor_marketplace" and FX.owner_of("/api/admin/cases/9") == "vendor_marketplace"
    assert FX.owner_of("/api/partner/leads/1/progress") == "vendor_marketplace"
    for p in ("/api/bookings", "/api/partner/jobs/1", "/api/admin/partners/1/ban", "/api/membership", "/api/home/x/rooms", "/api/my/activity", "/api/config/features"):
        assert FX.owner_of(p) is None, p


async def test_admin_toggle_is_audited_and_vendor_pulls_tez_on(env):
    c, d = env
    from fastapi import FastAPI as _F
    FX.app_admin = {"id": "a1", "role": "admin", "name": "Admin"}
    await FX.admin_set_features(FX.FeaturesIn(vendor_marketplace=True), FX.app_admin)
    assert (await FX.get(fresh=True)) == {"tez_ai": True, "vendor_marketplace": True, "home_profile": False}
    await FX.admin_set_features(FX.FeaturesIn(tez_ai=False), FX.app_admin)
    assert (await FX.get(fresh=True)) == {"tez_ai": False, "vendor_marketplace": False, "home_profile": False}
    assert await d.audit_logs.count_documents({"action": "features_changed"}) == 2
