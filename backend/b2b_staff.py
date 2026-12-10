"""Office staff: the people who sign in to the partner app. Plain name, mobile and PIN; no salary or booking settings."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only

staff_router = APIRouter(prefix="/api")


class StaffIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mobile: str = Field(min_length=10, max_length=16)
    pin: Optional[str] = Field(default=None, pattern=r"^\d{4}$")
    kind: str = Field(default="cleaner", pattern=r"^(cleaner|technician|supervisor)$")
    active: bool = True


def _card(u: dict, sites: list) -> dict:
    p = u.get("partner") or {}
    return {"id": u["id"], "name": u["name"], "mobile": u["mobile"], "status": u["status"], "kind": p.get("kind", "cleaner"), "sites": sites, "created_at": u.get("created_at"), "client_id": u.get("client_id") or ""}


@staff_router.get("/admin/b2b/staff-list")
async def staff_list(admin: dict = Depends(admin_only)):
    on: dict = {}
    async for s in db.b2b_sites.find({"status": "active"}, {"_id": 0, "name": 1, "client_id": 1, "staff": 1}):
        for m in s.get("staff", []):
            on.setdefault(m["partner_id"], []).append({"site": s["name"], "role": m["role"]})
    q = {"role": "partner", "partner.type": {"$nin": ["vendor", "crew"]}}
    names = {c["id"]: c["name"] async for c in db.b2b_clients.find({}, {"_id": 0, "id": 1, "name": 1})}
    return [{**_card(u, on.get(u["id"], [])), "client_name": names.get(u.get("client_id"), "")} async for u in db.users.find(q, {"_id": 0, "pin_hash": 0}).sort("name", 1)]


@staff_router.post("/admin/b2b/staff-list")
async def staff_add(body: StaffIn, admin: dict = Depends(admin_only)):
    if not body.pin:
        raise HTTPException(400, "Set a 4-digit PIN so they can sign in")
    mobile = normalize_mobile(body.mobile)
    if await db.blacklist.find_one({"mobile": mobile}):
        raise HTTPException(403, "This number is blacklisted")
    if await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "Someone already uses this mobile number")
    u = {"id": uid(), "name": body.name.strip(), "mobile": mobile, "email": None, "pin_hash": hash_pin(body.pin), "role": "partner",
         "status": "active" if body.active else "inactive", "source": "admin", "notif_prefs": {}, "session_version": 0, "created_at": now_iso(),
         "partner": {"type": "human", "engagement": "full_time", "kind": body.kind, "categories": [], "weekly": {}, "leave_dates": [], "areas": [], "online": True, "photo_url": ""}}
    await db.users.insert_one(u)
    await audit(admin, "b2b_staff_added", "user", u["id"])
    return _card(u, [])


@staff_router.put("/admin/b2b/staff-list/{pid}")
async def staff_edit(pid: str, body: StaffIn, admin: dict = Depends(admin_only)):
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u or (u.get("partner") or {}).get("type") in ("vendor", "crew"):
        raise HTTPException(404, "Staff member not found")
    if u["status"] == "banned":
        raise HTTPException(409, "This person is banned")
    mobile = normalize_mobile(body.mobile)
    if mobile != u["mobile"] and await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "Someone already uses this mobile number")
    sets = {"name": body.name.strip(), "mobile": mobile, "status": "active" if body.active else "inactive", "partner.kind": body.kind}
    inc = {}
    if body.pin:
        sets["pin_hash"] = hash_pin(body.pin)
        inc = {"session_version": 1}
    if not body.active:
        inc = {"session_version": 1}
    await db.users.update_one({"id": pid}, {"$set": sets, **({"$inc": inc} if inc else {})})
    await audit(admin, "b2b_staff_updated", "user", pid, {"pin_reset": bool(body.pin), "active": body.active})
    fresh = await db.users.find_one({"id": pid}, {"_id": 0, "pin_hash": 0})
    return _card(fresh, [])
