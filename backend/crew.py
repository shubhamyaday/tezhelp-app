"""Vendor crew: the people who work for a vendor (employees, full or part time). They sign in to the same partner app with phone + PIN.

Crew only ever see jobs their own vendor has given them. They are never offered TezHelp's own bookings and never appear in the in-house partner lists.
Admin can see every crew member, and can ban or blacklist any partner (in-house, vendor or crew). A banned account is signed out at once and its open jobs are handed back.
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_card, PUBLIC, _check_hours, DayHours, DEFAULT_WEEK
    from backend.vendors import vendor_only, _is_verified
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_card, PUBLIC, _check_hours, DayHours, DEFAULT_WEEK
    from vendors import vendor_only, _is_verified

crew_router = APIRouter(prefix="/api")
MAX_CREW = 25
LIVE_LEAD = ("won", "started", "redo_requested")


class CrewIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mobile: str = Field(min_length=10, max_length=16)
    pin: Optional[str] = Field(default=None, pattern=r"^\d{4}$")
    employment: Literal["full_time", "part_time"] = "full_time"
    photo_url: str = Field(default="", max_length=300)
    active: bool = True


async def _blacklisted(mobile: str) -> dict | None:
    return await db.blacklist.find_one({"mobile": mobile})


def crew_view(u: dict, jobs: int = 0) -> dict:
    c = partner_card(u)
    return {"id": c["id"], "name": c["name"], "mobile": c["mobile"], "status": c["status"], "photo_url": c["photo_url"], "employment": c["engagement"],
            "online": c["online"], "created_at": c["created_at"], "vendor_id": c["vendor_id"], "ban": c["ban"], "open_jobs": jobs}


async def _my_crew(cid: str, vendor: dict) -> dict:
    u = await db.users.find_one({"id": cid, "role": "partner", "partner.type": "crew", "partner.vendor_id": vendor["id"]}, PUBLIC)
    if not u:
        raise HTTPException(404, "Crew member not found")
    return u


# ------------------------------------------------------------------ vendor side
@crew_router.get("/vendor/crew")
async def my_crew(vendor: dict = Depends(vendor_only)):
    out = []
    async for u in db.users.find({"role": "partner", "partner.type": "crew", "partner.vendor_id": vendor["id"]}, PUBLIC).sort("name", 1):
        out.append(crew_view(u, await db.vendor_leads.count_documents({"crew_id": u["id"], "status": {"$in": list(LIVE_LEAD)}})))
    return out


@crew_router.post("/vendor/crew")
async def add_crew(body: CrewIn, vendor: dict = Depends(vendor_only)):
    if not _is_verified(vendor):
        raise HTTPException(403, "Your account is still being verified. You can add crew once it is.")
    if not body.pin:
        raise HTTPException(400, "Set a 4-digit login PIN for this crew member")
    if await db.users.count_documents({"role": "partner", "partner.type": "crew", "partner.vendor_id": vendor["id"], "status": {"$ne": "banned"}}) >= MAX_CREW:
        raise HTTPException(400, f"You can have up to {MAX_CREW} crew members")
    mobile = normalize_mobile(body.mobile)
    if await _blacklisted(mobile):
        raise HTTPException(403, "This person can't be added. Please contact TezHelp.")
    if await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "Someone already uses this mobile number")
    u = {"id": uid(), "name": body.name.strip(), "mobile": mobile, "email": None, "pin_hash": hash_pin(body.pin), "role": "partner",
         "status": "active" if body.active else "inactive", "source": "vendor", "notif_prefs": {}, "session_version": 0, "created_at": now_iso(),
         "partner": {"type": "crew", "vendor_id": vendor["id"], "engagement": body.employment, "photo_url": body.photo_url, "categories": [], "weekly": _check_hours({}),
                     "leave_dates": [], "online": True, "added_by": vendor["id"]}}
    await db.users.insert_one(u)
    await audit(vendor, "crew_created", "user", u["id"], {"vendor": vendor["id"], "employment": body.employment})
    for a in await _admins():
        await notify(a, "booking_update", "Vendor added a crew member", f"{((vendor.get('partner') or {}).get('vendor') or {}).get('business_name') or vendor['name']} added {u['name']} ({body.employment.replace('_', ' ')}).", "/admin", push=False)
    return crew_view(u)


@crew_router.put("/vendor/crew/{cid}")
async def edit_crew(cid: str, body: CrewIn, vendor: dict = Depends(vendor_only)):
    u = await _my_crew(cid, vendor)
    if u["status"] == "banned":
        raise HTTPException(403, "This account was suspended by TezHelp. Please contact TezHelp.")
    mobile = normalize_mobile(body.mobile)
    if mobile != u["mobile"]:
        if await _blacklisted(mobile):
            raise HTTPException(403, "This number can't be used. Please contact TezHelp.")
        if await db.users.find_one({"mobile": mobile}):
            raise HTTPException(409, "Someone already uses this mobile number")
    upd = {"name": body.name.strip(), "mobile": mobile, "status": "active" if body.active else "inactive", "partner.engagement": body.employment, "partner.photo_url": body.photo_url}
    inc = {}
    if body.pin:
        upd["pin_hash"] = hash_pin(body.pin)
        inc = {"session_version": 1}
    if not body.active:
        inc = {"session_version": 1}
    await db.users.update_one({"id": cid}, {"$set": upd, **({"$inc": inc} if inc else {})})
    if not body.active:
        await _release_jobs(u, "deactivated by the vendor")
    return crew_view(await db.users.find_one({"id": cid}, PUBLIC))


# ------------------------------------------------------------------ admin side: ban, blacklist, restore
async def _admins() -> list:
    return [a["id"] async for a in db.users.find({"role": "admin", "status": "active"}, {"id": 1}).limit(20)]


async def _release_jobs(u: dict, why: str) -> dict:
    """Hand back everything that has not started. Jobs already under way are flagged for an admin instead of being yanked."""
    pp = u.get("partner") or {}
    out = {"released": 0, "live": 0}
    if pp.get("type") == "crew":
        async for l in db.vendor_leads.find({"crew_id": u["id"], "status": {"$in": list(LIVE_LEAD)}}):
            if l["status"] == "won" and (l.get("progress") or "assigned") in ("assigned", "on_the_way", "arrived"):
                await db.vendor_leads.update_one({"id": l["id"]}, {"$unset": {"crew_id": "", "crew_name": ""}, "$set": {"progress": "", "needs_admin": True},
                                                 "$push": {"updates": {"at": now_iso(), "text": f"{u['name']} was removed from this job ({why}). The vendor needs to pick someone else.", "done": False}}})
                await notify(l["vendor_id"], "booking_update", "Crew member removed from a job", f"{u['name']} can't do the job any more ({why}). Please assign someone else.", "/partner")
                out["released"] += 1
            else:
                await db.vendor_leads.update_one({"id": l["id"]}, {"$set": {"needs_admin": True}})
                out["live"] += 1
    elif pp.get("type") not in ("vendor",):
        try:
            from backend.partners import auto_assign
        except ModuleNotFoundError:
            from partners import auto_assign
        async for b in db.bookings.find({"assigned_to": u["id"], "status": {"$in": ["confirmed", "in_progress"]}}):
            if b["status"] == "confirmed" and (b.get("progress") or "assigned") in ("assigned", "on_the_way", "arrived"):
                await db.bookings.update_one({"id": b["id"]}, {"$set": {"assigned_to": "", "assigned_name": "", "assigned_photo": "", "progress": "", "partner_ack": None},
                                                               "$push": {"history": {"at": now_iso(), "event": f"{u['name']} removed from this job ({why})"}}})
                fresh = await db.bookings.find_one({"id": b["id"]}, {"_id": 0})
                try:
                    await auto_assign(fresh)
                except Exception:
                    pass
                fresh = await db.bookings.find_one({"id": b["id"]}, {"_id": 0})
                if not fresh.get("assigned_to"):
                    await db.bookings.update_one({"id": b["id"]}, {"$set": {"needs_admin": True, "needs_admin_reason": f"{u['name']} was removed ({why}). Needs a new partner"}})
                out["released"] += 1
            else:
                await db.bookings.update_one({"id": b["id"]}, {"$set": {"needs_admin": True, "needs_admin_reason": f"{u['name']} was removed while the visit was under way"}})
                out["live"] += 1
    if out["released"] or out["live"]:
        for a in await _admins():
            await notify(a, "booking_update", "Jobs need attention", f"{u['name']} ({why}): {out['released']} handed back, {out['live']} already under way.", "/admin")
    return out


class BanIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300)
    blacklist: bool = False      # also stop the same mobile number from being added again, by anyone


async def _stop_salary(pid: str, admin: dict) -> None:
    """A banned partner's salary expense stops; it resumes if they are restored (see partner_salary.sync)."""
    try:
        try:
            from backend import partner_salary as m
        except ModuleNotFoundError:
            import partner_salary as m
        await m.sync(pid, admin)
    except Exception:  # noqa: BLE001
        pass


@crew_router.post("/admin/partners/{pid}/ban")
async def ban_partner(pid: str, body: BanIn, admin: dict = Depends(admin_only)):
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u:
        raise HTTPException(404, "Partner not found")
    if u["status"] == "banned":
        raise HTTPException(409, "Already banned")
    ban = {"reason": body.reason.strip(), "at": now_iso(), "by": admin["id"], "blacklist": body.blacklist, "was": u["status"]}
    await db.users.update_one({"id": pid}, {"$set": {"status": "banned", "partner.ban": ban, "partner.online": False}, "$inc": {"session_version": 1}})
    if body.blacklist:
        await db.blacklist.update_one({"mobile": u["mobile"]}, {"$set": {"mobile": u["mobile"], "name": u["name"], "reason": body.reason.strip(), "at": now_iso(), "by": admin["id"], "user_id": pid}}, upsert=True)
    pp = u.get("partner") or {}
    result = {"released": 0, "live": 0, "crew_suspended": 0}
    if pp.get("type") == "vendor":      # a vendor's crew can't work while the vendor is banned
        async for c in db.users.find({"role": "partner", "partner.type": "crew", "partner.vendor_id": pid, "status": {"$in": ["active", "inactive"]}}):
            await db.users.update_one({"id": c["id"]}, {"$set": {"status": "banned", "partner.ban": {"reason": "Their vendor was suspended", "at": now_iso(), "by": admin["id"], "via_vendor": True, "was": c["status"]}},
                                                         "$inc": {"session_version": 1}})
            result["crew_suspended"] += 1
    else:
        r = await _release_jobs(u, "suspended by TezHelp")
        result.update(r)
        if pp.get("type") == "crew" and pp.get("vendor_id"):
            await notify(pp["vendor_id"], "booking_update", "A crew member was suspended", f"{u['name']} was suspended by TezHelp.", "/partner")
    await _stop_salary(pid, admin)
    await audit(admin, "partner_banned", "user", pid, {"reason": body.reason, "blacklist": body.blacklist, **result})
    return {"ok": True, **result}


class UnbanIn(BaseModel):
    note: str = Field(default="", max_length=200)


@crew_router.post("/admin/partners/{pid}/unban")
async def unban_partner(pid: str, body: UnbanIn, admin: dict = Depends(admin_only)):
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u or u["status"] != "banned":
        raise HTTPException(404, "This partner is not banned")
    was = ((u.get("partner") or {}).get("ban") or {}).get("was") or "active"
    await db.users.update_one({"id": pid}, {"$set": {"status": was if was in ("active", "inactive") else "active"}, "$unset": {"partner.ban": ""}, "$inc": {"session_version": 1}})
    await db.blacklist.delete_many({"mobile": u["mobile"]})
    restored = 0
    if (u.get("partner") or {}).get("type") == "vendor":
        async for c in db.users.find({"role": "partner", "partner.type": "crew", "partner.vendor_id": pid, "status": "banned", "partner.ban.via_vendor": True}):
            await db.users.update_one({"id": c["id"]}, {"$set": {"status": ((c.get("partner") or {}).get("ban") or {}).get("was", "active")}, "$unset": {"partner.ban": ""}, "$inc": {"session_version": 1}})
            restored += 1
    await _stop_salary(pid, admin)
    await audit(admin, "partner_unbanned", "user", pid, {"note": body.note, "crew_restored": restored})
    return {"ok": True, "crew_restored": restored}


@crew_router.get("/admin/blacklist")
async def blacklist(admin: dict = Depends(admin_only)):
    return await db.blacklist.find({}, {"_id": 0}).sort("at", -1).to_list(500)
