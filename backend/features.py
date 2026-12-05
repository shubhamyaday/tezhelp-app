"""Launch switches. TezHelp launches with one-time services and membership only.
Tez AI and the vendor marketplace are built but OFF until phase 2. Turning one on is one switch in Admin, no deploy.

 - tez_ai              Tez chat, requests, autopilot, proposals, the Tez admin screens
 - home_profile        "Set up your home": home profile, floor plan, appliances, care calendar. The address is still collected at purchase.
 - vendor_marketplace  independent vendors: quotes, jobs, vendor app. Needs tez_ai (requests start in Tez), so it is off whenever Tez AI is off.

When a feature is off its API routes answer 404 "not available yet", its background jobs idle, and the apps hide it.
"""
import time

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

features_router = APIRouter(prefix="/api")
DEFAULTS = {"tez_ai": False, "vendor_marketplace": False, "home_profile": False}
LABELS = {"tez_ai": "Tez AI (chat, requests, autopilot)", "vendor_marketplace": "Vendor marketplace (quotes and vendor jobs)",
          "home_profile": "My Home profile (setup, floor plan, appliances, care calendar)"}

# Path prefixes each feature owns. Own-partner routes (/api/partner/jobs, /api/admin/partners, payouts, bookings, memberships, My Home) are NOT here.
OWNED = {
    "tez_ai": ("/api/te/", "/api/admin/te/", "/api/admin/ops/", "/api/admin/agent/"),
    "vendor_marketplace": ("/api/vendor/", "/api/partner/leads/", "/api/admin/vendor-", "/api/admin/te-requests/", "/api/admin/lead-extras/", "/api/admin/cases"),
}
_cache: dict = {"at": 0.0, "v": dict(DEFAULTS)}


def _effective(raw: dict) -> dict:
    v = {k: bool((raw or {}).get(k, d)) for k, d in DEFAULTS.items()}
    v["vendor_marketplace"] = v["vendor_marketplace"] and v["tez_ai"]
    return v


async def get(fresh: bool = False) -> dict:
    if not fresh and time.monotonic() - _cache["at"] < 15:
        return _cache["v"]
    doc = await db.settings.find_one({"id": "global"}, {"_id": 0, "features": 1}) or {}
    _cache.update(at=time.monotonic(), v=_effective(doc.get("features")))
    return _cache["v"]


async def on(name: str) -> bool:
    return bool((await get()).get(name))


def owner_of(path: str) -> str | None:
    for name, prefixes in OWNED.items():
        if any(path.startswith(p) or path == p.rstrip("/") for p in prefixes):
            return name
    return None


class FeatureGate(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        name = owner_of(request.url.path)
        if name and request.method != "OPTIONS" and not (await get()).get(name):
            return JSONResponse({"detail": "This isn't available yet."}, status_code=404)
        return await call_next(request)


class FeaturesIn(BaseModel):
    tez_ai: bool | None = None
    vendor_marketplace: bool | None = None
    home_profile: bool | None = None


@features_router.get("/config/features")
async def public_features():
    return await get()


@features_router.get("/admin/features")
async def admin_get_features(admin: dict = Depends(admin_user)):
    doc = await db.settings.find_one({"id": "global"}, {"_id": 0, "features": 1}) or {}
    return {"features": _effective(doc.get("features")), "stored": doc.get("features") or {}, "labels": LABELS}


@features_router.put("/admin/features")
async def admin_set_features(body: FeaturesIn, admin: dict = Depends(admin_user)):
    cur = ((await db.settings.find_one({"id": "global"}, {"_id": 0, "features": 1})) or {}).get("features") or {}
    new = {**cur, **{k: v for k, v in body.model_dump().items() if v is not None}}
    if body.tez_ai is False:
        new["vendor_marketplace"] = False          # switching Tez off takes the marketplace with it
    elif new.get("vendor_marketplace") and not new.get("tez_ai", False):
        new["tez_ai"] = True                       # vendor jobs start as Tez requests, so turning them on turns Tez on
    await db.settings.update_one({"id": "global"}, {"$set": {"features": new}}, upsert=True)
    await audit(admin, "features_changed", "settings", "global", {"before": cur, "after": new})
    _cache["at"] = 0.0
    return {"features": await get(fresh=True)}
