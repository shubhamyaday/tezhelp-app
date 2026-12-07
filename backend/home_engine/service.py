"""Home Management Engine: persistence and workflows. Reads/writes TezHelp's own collections through `core.db`.

Collections added: home_profiles, home_rooms, home_bathrooms, home_kitchens, home_assets, home_inspections,
home_inspection_entitlements, home_care_plans, home_schedules, home_visit_tasks. Existing: households, memberships, bookings, services.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import HTTPException

try:
    from backend import core as C
except ModuleNotFoundError:  # pragma: no cover
    import core as C  # type: ignore

from . import logic as L

log = logging.getLogger("home")
OPEN_INSPECTION = ("scheduled", "in_progress")
GRID = 12


def db():
    return C.db


# ------------------------------------------------------------------ settings
async def cfg() -> dict:
    s = await db().settings.find_one({"id": "global"}, {"home_engine": 1}) or {}
    return L.merged(s.get("home_engine"))


async def raw_overrides() -> dict:
    return ((await db().settings.find_one({"id": "global"}, {"home_engine": 1})) or {}).get("home_engine") or {}


# ------------------------------------------------------------------ access
async def household_for(user: dict, hid: str, *, write: bool = False) -> dict:
    hh = await db().households.find_one({"id": hid, "archived": {"$ne": True}}, {"_id": 0})
    if not hh:
        raise HTTPException(404, "Household not found")
    role = user.get("role")
    if role == "admin" or hh.get("user_id") == user["id"]:
        return hh
    if role == "partner" and await db().home_inspections.find_one({"household_id": hid, "pro_id": user["id"], "status": {"$in": list(OPEN_INSPECTION)}}):
        return hh                                    # the assigned inspector may work on this home only while the inspection is open
    raise HTTPException(404, "Household not found")  # never reveal that someone else's household exists


async def owner_only(user: dict, hid: str) -> dict:
    hh = await household_for(user, hid)
    if user.get("role") != "admin" and hh.get("user_id") != user["id"]:
        raise HTTPException(403, "Only the household owner can do this")
    return hh


def _strip(d: dict | None) -> dict | None:
    if d is None:
        return None
    d.pop("_id", None)
    return d


# ------------------------------------------------------------------ profile + entities
async def ensure_profile(hh: dict, membership: dict | None = None) -> dict:
    p = await db().home_profiles.find_one({"household_id": hh["id"]}, {"_id": 0})
    if p:
        if membership and p.get("membership_id") != membership["id"]:
            await db().home_profiles.update_one({"household_id": hh["id"]}, {"$set": {"membership_id": membership["id"]}})
            p["membership_id"] = membership["id"]
        return p
    p = {"id": C.uid(), "household_id": hh["id"], "owner_id": hh["user_id"], "membership_id": (membership or {}).get("id"),
         "details": {}, "score": 0, "created_at": C.now_iso(), "updated_at": C.now_iso()}
    await db().home_profiles.insert_one(dict(p))
    for i in range(max(1, int(hh.get("bathrooms") or 1))):     # bathroom count on the household drives the bathroom entities
        await add_room(hh["id"], {"name": f"Bathroom {i + 1}", "type": "bathroom"}, refresh=False)
    return p


async def _entities(hid: str) -> dict[str, list[dict]]:
    out = {}
    for key, col in (("rooms", "home_rooms"), ("bathrooms", "home_bathrooms"), ("kitchens", "home_kitchens"), ("assets", "home_assets")):
        out[key] = await db()[col].find({"household_id": hid}, {"_id": 0}).sort("created_at", 1).to_list(500)
    return out


def _decorate_asset(a: dict, conf: dict, today: date) -> dict:
    interval = a.get("interval_days") or conf["asset_intervals_days"].get(a["category"])
    n = L.next_service_on(a.get("last_service_on"), a.get("installed_on"), interval)
    return {**a, "interval_days": interval, "next_service_on": n, "maintenance_state": L.maintenance_state(n, today, conf["maintenance_soon_days"])}


async def refresh_profile(hid: str) -> dict:
    conf = await cfg()
    hh = await db().households.find_one({"id": hid}, {"_id": 0}) or {}
    p = await db().home_profiles.find_one({"household_id": hid}, {"_id": 0}) or {"details": {}}
    e = await _entities(hid)
    parts = L.parts_fraction(hh, p, e["rooms"], e["bathrooms"], e["kitchens"], e["assets"], conf)
    score = L.completion_score(parts, conf["weights"])
    await db().home_profiles.update_one({"household_id": hid}, {"$set": {"score": score, "parts": parts, "updated_at": C.now_iso()}})
    return {"score": score, "parts": parts}


# ---- rooms
def _clean_pos(pos: dict | None) -> dict | None:
    if not pos:
        return None
    try:
        x, y, w, h = (int(pos[k]) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "Position needs x, y, w and h")
    if w < 1 or h < 1 or x < 0 or y < 0 or x + w > GRID or y + h > GRID:
        raise HTTPException(400, f"Room must fit inside the {GRID}x{GRID} floor grid")
    return {"x": x, "y": y, "w": w, "h": h}


def _overlaps(a: dict, b: dict) -> bool:
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


async def _check_free(hid: str, floor: int, pos: dict | None, skip: str | None = None) -> None:
    if not pos:
        return
    async for r in db().home_rooms.find({"household_id": hid, "floor": floor}, {"_id": 0}):
        if r["id"] != skip and r.get("pos") and _overlaps(pos, r["pos"]):
            raise HTTPException(409, f"That spot is taken by {r['name']}")


async def add_room(hid: str, data: dict, *, refresh: bool = True) -> dict:
    if data.get("type") not in L.ROOM_TYPES:
        raise HTTPException(400, "Unknown room type")
    if await db().home_rooms.count_documents({"household_id": hid}) >= 40:
        raise HTTPException(400, "A home can have up to 40 rooms")
    floor = int(data.get("floor") or 0)
    pos = _clean_pos(data.get("pos"))
    await _check_free(hid, floor, pos)
    room = {"id": C.uid(), "household_id": hid, "name": (data.get("name") or data["type"].replace("_", " ").title())[:60], "type": data["type"],
            "floor": floor, "size_sqft": data.get("size_sqft"), "notes": (data.get("notes") or "")[:500],
            "service_preferences": (data.get("service_preferences") or "")[:300], "pos": pos, "photos": [], "created_at": C.now_iso()}
    await db().home_rooms.insert_one(dict(room))
    if room["type"] == "bathroom":
        await db().home_bathrooms.insert_one({"id": C.uid(), "household_id": hid, "room_id": room["id"], "label": room["name"], "created_at": C.now_iso()})
    if room["type"] == "kitchen":
        await db().home_kitchens.insert_one({"id": C.uid(), "household_id": hid, "room_id": room["id"], "created_at": C.now_iso()})
    if refresh:
        await refresh_profile(hid)
    return room


async def update_room(hid: str, rid: str, data: dict) -> dict:
    r = await db().home_rooms.find_one({"id": rid, "household_id": hid}, {"_id": 0})
    if not r:
        raise HTTPException(404, "Room not found")
    upd = {k: data[k] for k in ("name", "size_sqft", "notes", "service_preferences") if k in data}
    if "floor" in data:
        upd["floor"] = int(data["floor"] or 0)
    if "pos" in data:
        upd["pos"] = _clean_pos(data["pos"])
    await _check_free(hid, upd.get("floor", r["floor"]), upd.get("pos", r.get("pos")), skip=rid)
    if "name" in upd:
        upd["name"] = str(upd["name"])[:60]
    await db().home_rooms.update_one({"id": rid}, {"$set": upd})
    if r["type"] == "bathroom" and "name" in upd:
        await db().home_bathrooms.update_one({"room_id": rid}, {"$set": {"label": upd["name"]}})
    await refresh_profile(hid)
    return _strip(await db().home_rooms.find_one({"id": rid}))


async def delete_room(hid: str, rid: str) -> None:
    r = await db().home_rooms.find_one({"id": rid, "household_id": hid})
    if not r:
        raise HTTPException(404, "Room not found")
    await db().home_rooms.delete_one({"id": rid})
    await db().home_bathrooms.delete_many({"room_id": rid})
    await db().home_kitchens.delete_many({"room_id": rid})
    await db().home_assets.update_many({"room_id": rid}, {"$set": {"room_id": None}})
    await refresh_profile(hid)


BATH_FIELDS = ["bathroom_type", "size_sqft", "shower_area", "wc_type", "washbasin", "shower_glass", "tiles", "exhaust_fan", "water_stains",
               "condition", "cleaning_preferences", "special_instructions", "label"]
KITCHEN_FIELDS = ["kitchen_type", "size_sqft", "countertop", "sink", "stove", "chimney", "exhaust", "cabinets", "refrigerator", "other_assets",
                  "condition", "notes", "cleaning_preferences"]


async def update_profile_entity(col: str, fields: list[str], hid: str, eid: str, data: dict, *, source: str) -> dict:
    d = await db()[col].find_one({"id": eid, "household_id": hid}, {"_id": 0})
    if not d:
        raise HTTPException(404, "Not found")
    upd = {k: (str(v)[:300] if isinstance(v, str) else v) for k, v in data.items() if k in fields}
    if not upd:
        raise HTTPException(400, "Nothing to update")
    await db()[col].update_one({"id": eid}, {"$set": {**upd, "updated_at": C.now_iso(), "updated_by": source}})
    await refresh_profile(hid)
    return _strip(await db()[col].find_one({"id": eid}))


# ---- assets
async def add_asset(hid: str, data: dict, *, source: str) -> dict:
    if data.get("category") not in L.ASSET_CATEGORIES:
        raise HTTPException(400, "Unknown asset category")
    if await db().home_assets.count_documents({"household_id": hid}) >= 100:
        raise HTTPException(400, "Asset limit reached")
    for k in ("installed_on", "last_service_on", "warranty_until"):
        if data.get(k):
            try:
                date.fromisoformat(data[k])
            except ValueError:
                raise HTTPException(400, f"{k} must be a date (YYYY-MM-DD)")
    a = {"id": C.uid(), "household_id": hid, "room_id": data.get("room_id"), "category": data["category"], "label": (data.get("label") or "")[:60],
         "brand": (data.get("brand") or "")[:60], "model": (data.get("model") or "")[:60], "installed_on": data.get("installed_on"),
         "last_service_on": data.get("last_service_on"), "warranty_until": data.get("warranty_until"),
         "interval_days": data.get("interval_days"), "notes": (data.get("notes") or "")[:500], "photos": [],
         "history": [{"on": data["last_service_on"], "note": "Recorded when added", "by": source}] if data.get("last_service_on") else [],
         "source": source, "created_at": C.now_iso()}
    await db().home_assets.insert_one(dict(a))
    await refresh_profile(hid)
    return a


async def update_asset(hid: str, aid: str, data: dict) -> dict:
    a = await db().home_assets.find_one({"id": aid, "household_id": hid})
    if not a:
        raise HTTPException(404, "Asset not found")
    allowed = ("label", "brand", "model", "installed_on", "last_service_on", "warranty_until", "interval_days", "notes", "room_id")
    upd = {k: data[k] for k in allowed if k in data}
    for k in ("installed_on", "last_service_on", "warranty_until"):
        if upd.get(k):
            try:
                date.fromisoformat(upd[k])
            except ValueError:
                raise HTTPException(400, f"{k} must be a date (YYYY-MM-DD)")
    await db().home_assets.update_one({"id": aid}, {"$set": upd})
    await refresh_profile(hid)
    return _strip(await db().home_assets.find_one({"id": aid}))


async def record_service(hid: str, aid: str, on: str, note: str, by: str) -> dict:
    try:
        date.fromisoformat(on)
    except ValueError:
        raise HTTPException(400, "Date must be YYYY-MM-DD")
    if date.fromisoformat(on) > C.today_ist():
        raise HTTPException(400, "A service can't be recorded in the future")
    if not await db().home_assets.find_one({"id": aid, "household_id": hid}):
        raise HTTPException(404, "Asset not found")
    await db().home_assets.update_one({"id": aid}, {"$set": {"last_service_on": on},
                                                    "$push": {"history": {"on": on, "note": note[:200], "by": by}}})
    return _strip(await db().home_assets.find_one({"id": aid}))


async def delete_asset(hid: str, aid: str) -> None:
    res = await db().home_assets.delete_one({"id": aid, "household_id": hid})
    if not res.deleted_count:
        raise HTTPException(404, "Asset not found")
    await refresh_profile(hid)


# ------------------------------------------------------------------ details / address
DETAIL_FIELDS = ["home_type", "size_sqft", "occupants", "preferred_contact", "service_hours", "access_instructions", "preferences", "name_label",
                 "weekdays"]


async def save_details(hid: str, data: dict) -> dict:
    upd = {f"details.{k}": data[k] for k in DETAIL_FIELDS if k in data}
    if not upd:
        raise HTTPException(400, "Nothing to update")
    await db().home_profiles.update_one({"household_id": hid}, {"$set": {**upd, "updated_at": C.now_iso()}})
    mirror = {k: data[k] for k in ("access_instructions", "preferences") if k in data and isinstance(data[k], str)}
    if mirror:
        await db().households.update_one({"id": hid}, {"$set": {k: v[:400] for k, v in mirror.items()}})
        try:
            from backend.household_sync import sync_bookings
        except ModuleNotFoundError:
            from household_sync import sync_bookings
        await sync_bookings(db(), hid)
    await refresh_profile(hid)
    return await db().home_profiles.find_one({"household_id": hid}, {"_id": 0})


def address_complete(hh: dict) -> bool:
    return all(str(hh.get(k) or "").strip() for k in ("flat", "society", "locality", "pincode"))


async def fill_address(hid: str, data: dict) -> dict:
    """Allowed only while the address is incomplete (first setup). Changing a complete address on an active membership
    stays on the existing admin-approval path (PUT /api/households)."""
    hh = await db().households.find_one({"id": hid}, {"_id": 0})
    if address_complete(hh):
        raise HTTPException(409, "The address is already set. To change it, use Profile > Households; changes go to TezHelp for approval.")
    upd = {k: str(data[k]).strip()[:120] for k in ("name", "flat", "society", "address", "locality", "city", "pincode") if data.get(k)}
    await db().households.update_one({"id": hid}, {"$set": upd})
    try:
        from backend.household_sync import sync_bookings
    except ModuleNotFoundError:
        from household_sync import sync_bookings
    await sync_bookings(db(), hid)                      # visits already booked follow the completed address
    await refresh_profile(hid)
    return await db().households.find_one({"id": hid}, {"_id": 0})


# ------------------------------------------------------------------ membership hook
def plan_home(m: dict | None) -> dict:
    return ((m or {}).get("plan_snapshot") or {}).get("home") or {}


def tier_of(m: dict | None) -> str:
    return (plan_home(m).get("tier") or "").lower() or "standard"


async def on_membership_activated(m: dict, address: dict | None = None) -> dict:
    """Idempotent. Links the membership to ONE household (never creates a duplicate), builds the home profile, and for Gold grants the
    one-time inspection entitlement. Failure here must never undo a verified payment, so callers catch and log."""
    if m.get("home_linked"):
        return m
    hid = m.get("household_id")
    hh = await db().households.find_one({"id": hid, "user_id": m["user_id"], "archived": {"$ne": True}}, {"_id": 0}) if hid else None
    if not hh:   # reuse the customer's existing household before creating a new one
        hh = await db().households.find_one({"user_id": m["user_id"], "archived": {"$ne": True}}, {"_id": 0}, sort=[("created_at", 1)])
    if not hh:
        a = address or {}
        hh = {"id": C.uid(), "user_id": m["user_id"], "name": a.get("name") or "My Home", "flat": a.get("flat", ""), "society": a.get("society", ""),
              "address": a.get("address", ""), "locality": a.get("locality", ""), "city": a.get("city") or "Gurugram",
              "pincode": a.get("pincode", ""), "access_instructions": "", "bathrooms": int(a.get("bathrooms") or 1), "preferences": "",
              "created_at": C.now_iso(), "created_by": "membership"}
        await db().households.insert_one(dict(hh))
    await db().memberships.update_one({"id": m["id"], "home_linked": {"$ne": True}}, {"$set": {"household_id": hh["id"], "home_linked": True}})
    m = {**m, "household_id": hh["id"], "home_linked": True}
    await ensure_profile(hh, m)
    if tier_of(m) == "gold" and plan_home(m).get("inspection", {}).get("included", True):
        if not await db().home_inspection_entitlements.find_one({"household_id": hh["id"]}):   # one-time per household, never recurs on renewal
            await db().home_inspection_entitlements.insert_one({"id": C.uid(), "household_id": hh["id"], "user_id": m["user_id"], "membership_id": m["id"],
                                                                "granted": 1, "consumed": 0, "reason": "gold_onboarding", "created_at": C.now_iso()})
    await C.audit({"id": m["user_id"]}, "home_linked", "membership", m["id"], {"household_id": hh["id"], "tier": tier_of(m)})
    return m


# ------------------------------------------------------------------ inspections
async def entitlement(hid: str) -> dict:
    rows = await db().home_inspection_entitlements.find({"household_id": hid}, {"_id": 0}).to_list(20)
    granted, consumed = sum(r["granted"] for r in rows), sum(r["consumed"] for r in rows)
    return {"granted": granted, "consumed": consumed, "available": max(0, granted - consumed)}


async def current_inspection(hid: str) -> dict | None:
    return await db().home_inspections.find_one({"household_id": hid, "status": {"$in": [*OPEN_INSPECTION, "completed"]}}, {"_id": 0},
                                                sort=[("created_at", -1)])


async def inspection_slots(days: int | None = None) -> list[dict]:
    conf = (await cfg())["inspection"]
    out = []
    today = C.today_ist()
    for i in range(1, int(days or conf["days_ahead"]) + 1):
        d = (today + timedelta(days=i)).isoformat()
        slots = []
        for t in conf["times"]:
            used = await db().home_inspections.count_documents({"date": d, "slot": t, "status": {"$in": list(OPEN_INSPECTION)}})
            if used < conf["capacity_per_slot"]:
                slots.append({"time": t, "remaining": conf["capacity_per_slot"] - used})
        if slots:
            out.append({"date": d, "slots": slots})
    return out


async def _validate_slot(d: str, t: str, skip: str | None = None) -> None:
    free = {x["date"]: {s["time"] for s in x["slots"]} for x in await inspection_slots()}
    if t not in free.get(d, set()):
        mine = await db().home_inspections.find_one({"id": skip, "date": d, "slot": t}) if skip else None
        if not mine:
            raise HTTPException(409, "That time is no longer available. Please pick another.")


async def schedule_inspection(hh: dict, user: dict, d: str, t: str, *, by_admin: bool = False) -> dict:
    ent = await entitlement(hh["id"])
    if ent["available"] < 1:
        raise HTTPException(409, "No home inspection is included for this household. Ask Tez or contact support for an additional one.")
    if await db().home_inspections.find_one({"household_id": hh["id"], "status": {"$in": list(OPEN_INSPECTION)}}):
        raise HTTPException(409, "An inspection is already scheduled. You can reschedule it instead.")
    if not address_complete(hh):
        raise HTTPException(400, "Please complete your address first so the specialist can find you.")
    await _validate_slot(d, t)
    m = await db().memberships.find_one({"household_id": hh["id"], "status": "active"}, {"_id": 0}, sort=[("created_at", -1)])
    conf = (await cfg())["inspection"]
    insp = {"id": C.uid(), "household_id": hh["id"], "user_id": hh["user_id"], "membership_id": (m or {}).get("id"), "date": d, "slot": t,
            "status": "scheduled", "pro_id": None, "reschedules": 0, "duration_mins": int(conf["duration_mins"]),
            "address": {k: hh.get(k) for k in ("flat", "society", "address", "locality", "city", "pincode")},
            "sections": {}, "maintenance": {}, "recommendations": [], "history": [{"at": C.now_iso(), "event": f"scheduled for {d} {t}"}],
            "created_at": C.now_iso()}
    await db().home_inspections.insert_one(dict(insp))
    await C.notify(hh["user_id"], "booking_confirmed", "Home inspection scheduled", f"Your specialist visits on {d} at {t}.", "/my-home",
                   dedupe=f"insp:sched:{insp['id']}:{d}:{t}")
    await C.audit(user, "inspection_scheduled", "inspection", insp["id"], {"date": d, "slot": t, "by_admin": by_admin})
    return _strip(insp)


async def reschedule_inspection(insp_id: str, user: dict, d: str, t: str, *, force: bool = False) -> dict:
    insp = await db().home_inspections.find_one({"id": insp_id, "status": "scheduled"}, {"_id": 0})
    if not insp:
        raise HTTPException(404, "No scheduled inspection to change")
    conf = (await cfg())["inspection"]
    if not force:
        if insp["reschedules"] >= int(conf["max_reschedules"]):
            raise HTTPException(409, f"This inspection has already been rescheduled {conf['max_reschedules']} times. Ask Tez or contact support.")
        hours = (C.slot_datetime(insp["date"], insp["slot"]) - C.now()).total_seconds() / 3600
        if hours < float(conf["reschedule_cutoff_hours"]):
            raise HTTPException(409, f"Inspections can be rescheduled up to {conf['reschedule_cutoff_hours']} hours before the visit.")
    await _validate_slot(d, t, skip=insp_id)
    await db().home_inspections.update_one({"id": insp_id}, {"$set": {"date": d, "slot": t}, "$inc": {"reschedules": 1},
                                                             "$push": {"history": {"at": C.now_iso(), "event": f"rescheduled to {d} {t}"}}})
    await C.notify(insp["user_id"], "booking_update", "Home inspection rescheduled", f"Now on {d} at {t}.", "/my-home", dedupe=f"insp:re:{insp_id}:{d}:{t}")
    return _strip(await db().home_inspections.find_one({"id": insp_id}))


async def cancel_inspection(insp_id: str, user: dict) -> dict:
    res = await db().home_inspections.update_one({"id": insp_id, "status": "scheduled"}, {"$set": {"status": "cancelled"},
                                                 "$push": {"history": {"at": C.now_iso(), "event": "cancelled"}}})
    if not res.modified_count:
        raise HTTPException(404, "No scheduled inspection to cancel")
    return {"ok": True, "entitlement": "kept"}      # cancelling never consumes the entitlement


async def assign_inspector(insp_id: str, pro_id: str, admin: dict) -> dict:
    pro = await db().users.find_one({"id": pro_id, "role": "partner", "status": "active"}, {"_id": 0, "name": 1})
    if not pro:
        raise HTTPException(404, "Professional not found")
    res = await db().home_inspections.update_one({"id": insp_id, "status": {"$in": list(OPEN_INSPECTION)}}, {"$set": {"pro_id": pro_id, "pro_name": pro["name"]},
                                                 "$push": {"history": {"at": C.now_iso(), "event": f"assigned to {pro['name']}"}}})
    if not res.modified_count:
        raise HTTPException(404, "Inspection not found or already closed")
    insp = await db().home_inspections.find_one({"id": insp_id}, {"_id": 0})
    await C.notify(pro_id, "booking_update", "Home inspection assigned", f"{insp['date']} at {insp['slot']}", "/partner", dedupe=f"insp:pro:{insp_id}:{pro_id}")
    await C.notify(insp["user_id"], "booking_update", "Your home specialist is assigned", f"{pro['name']} will visit on {insp['date']} at {insp['slot']}.",
                   "/my-home", dedupe=f"insp:cust:{insp_id}:{pro_id}")
    await C.audit(admin, "inspection_assigned", "inspection", insp_id, {"pro_id": pro_id})
    return insp


async def start_inspection(insp_id: str, user: dict) -> dict:
    q = {"id": insp_id, "status": {"$in": list(OPEN_INSPECTION)}}
    if user.get("role") == "partner":
        q["pro_id"] = user["id"]
    res = await db().home_inspections.update_one(q, {"$set": {"status": "in_progress", "started_at": C.now_iso()},
                                                     "$push": {"history": {"at": C.now_iso(), "event": "started"}}})
    if not res.modified_count:
        raise HTTPException(404, "Inspection not found")
    return _strip(await db().home_inspections.find_one({"id": insp_id}))


SECTIONS = ("bathrooms", "kitchen", "rooms", "appliances", "maintenance")
MAINT_KEYS = ("plumbing", "electrical", "leakage", "dampness")


async def save_checklist(insp_id: str, user: dict, data: dict) -> dict:
    q = {"id": insp_id, "status": "in_progress"}
    if user.get("role") == "partner":
        q["pro_id"] = user["id"]
    insp = await db().home_inspections.find_one(q, {"_id": 0})
    if not insp:
        raise HTTPException(409, "Start the inspection first (or it is not assigned to you)")
    upd: dict[str, Any] = {}
    for s, v in (data.get("sections") or {}).items():
        if s not in SECTIONS:
            raise HTTPException(400, f"Unknown section {s}")
        upd[f"sections.{s}"] = {"done": bool(v.get("done")), "notes": str(v.get("notes") or "")[:600]}
    if "maintenance" in data:
        m = data["maintenance"] or {}
        upd["maintenance"] = {**{k: m.get(k) for k in MAINT_KEYS if m.get(k) in ("none", "minor", "major")}, "notes": str(m.get("notes") or "")[:800]}
    if "recommendations" in data:
        recs = [{"title": str(r.get("title") or "")[:120], "detail": str(r.get("detail") or "")[:300], "room_id": r.get("room_id")}
                for r in data["recommendations"][:20] if str(r.get("title") or "").strip()]
        upd["recommendations"] = recs
    if not upd:
        raise HTTPException(400, "Nothing to save")
    await db().home_inspections.update_one({"id": insp_id}, {"$set": upd})
    return _strip(await db().home_inspections.find_one({"id": insp_id}))


async def completion_gaps(insp: dict) -> list[str]:
    """The inspection is complete only after the required checklist and profile data are in."""
    conf = (await cfg())["inspection"]
    gaps = []
    e = await _entitiesAsync(insp["household_id"])
    for sec in conf["required_sections"]:
        if not (insp.get("sections", {}).get(sec) or {}).get("done"):
            gaps.append(f"Mark the {sec} section done")
    if "bathrooms" in conf["required_sections"] and any(not b.get("condition") for b in e["bathrooms"]):
        gaps.append("Record the condition of every bathroom")
    if "kitchen" in conf["required_sections"] and not any(k.get("condition") for k in e["kitchens"]):
        gaps.append("Record the kitchen condition (add a kitchen room if the home has one)")
    if "maintenance" in conf["required_sections"] and not all(k in (insp.get("maintenance") or {}) for k in MAINT_KEYS):
        gaps.append("Answer plumbing, electrical, leakage and dampness (none / minor / major)")
    return gaps


async def _entitiesAsync(hid: str) -> dict:
    return await _entities(hid)


async def complete_inspection(insp_id: str, user: dict) -> dict:
    q = {"id": insp_id, "status": "in_progress"}
    if user.get("role") == "partner":
        q["pro_id"] = user["id"]
    insp = await db().home_inspections.find_one(q, {"_id": 0})
    if not insp:
        raise HTTPException(409, "Inspection is not in progress")
    gaps = await completion_gaps(insp)
    if gaps:
        raise HTTPException(422, {"message": "The inspection can't be completed yet.", "missing": gaps})
    won = await db().home_inspections.update_one({"id": insp_id, "status": "in_progress"},
                                                 {"$set": {"status": "completed", "completed_at": C.now_iso()},
                                                  "$push": {"history": {"at": C.now_iso(), "event": "completed"}}})
    if won.modified_count:    # consume exactly once
        rows = await db().home_inspection_entitlements.find({"household_id": insp["household_id"]}, {"_id": 0}).sort("created_at", 1).to_list(20)
        ent = next((r for r in rows if r["consumed"] < r["granted"]), None)
        if ent:
            await db().home_inspection_entitlements.update_one({"id": ent["id"], "consumed": {"$lt": ent["granted"]}}, {"$inc": {"consumed": 1}})
        await db().home_profiles.update_one({"household_id": insp["household_id"]}, {"$set": {"assisted_complete": True}})
        await generate_care_plan(insp["household_id"], reason="inspection_completed")
        await C.notify(insp["user_id"], "booking_update", "Your home inspection report is ready", "See your home care plan in My Home.", "/my-home",
                       dedupe=f"insp:done:{insp_id}")
        await C.audit(user, "inspection_completed", "inspection", insp_id, {})
    return _strip(await db().home_inspections.find_one({"id": insp_id}))


async def grant_extra_inspection(hid: str, admin: dict, reason: str) -> dict:
    hh = await db().households.find_one({"id": hid}, {"_id": 0})
    if not hh:
        raise HTTPException(404, "Household not found")
    await db().home_inspection_entitlements.insert_one({"id": C.uid(), "household_id": hid, "user_id": hh["user_id"], "granted": 1, "consumed": 0,
                                                        "reason": f"admin: {reason[:200]}", "granted_by": admin["id"], "created_at": C.now_iso()})
    await C.audit(admin, "inspection_extra_granted", "household", hid, {"reason": reason[:200]})
    return await entitlement(hid)


# ------------------------------------------------------------------ care plan
async def generate_care_plan(hid: str, reason: str = "manual") -> dict:
    conf = await cfg()
    hh = await db().households.find_one({"id": hid}, {"_id": 0}) or {}
    e = await _entities(hid)
    m = await db().memberships.find_one({"household_id": hid, "status": {"$in": ["active", "paused"]}}, {"_id": 0}, sort=[("created_at", -1)])
    services = {s["id"]: s async for s in db().services.find({"active": True}, {"_id": 0})}
    today = C.today_ist()
    assets = [_decorate_asset(a, conf, today) for a in e["assets"]]
    insp = await db().home_inspections.find_one({"household_id": hid, "status": "completed"}, {"_id": 0}, sort=[("completed_at", -1)])
    items = L.build_care_plan(assets=assets, today=today, soon_days=conf["maintenance_soon_days"], included=(m or {}).get("entitlements") or [],
                              services=services, in_plan_ids={x["service_id"] for x in (m or {}).get("entitlements") or []},
                              recommendations=(insp or {}).get("recommendations") or [], bathrooms=len(e["bathrooms"]) or int(hh.get("bathrooms") or 0),
                              has_kitchen=bool(e["kitchens"]))
    prev = await db().home_care_plans.find_one({"household_id": hid}, {"_id": 0}, sort=[("version", -1)])
    plan = {"id": C.uid(), "household_id": hid, "version": (prev or {}).get("version", 0) + 1, "reason": reason, "generated_at": C.now_iso(),
            "items": items, "note": "Recommendations are suggestions. Nothing paid is added to your bill or schedule unless you confirm it."}
    await db().home_care_plans.insert_one(dict(plan))
    return plan


async def latest_care_plan(hid: str) -> dict | None:
    return await db().home_care_plans.find_one({"household_id": hid}, {"_id": 0}, sort=[("version", -1)])


async def accept_care_item(hid: str, user: dict, index: int) -> dict:
    """The customer confirms interest in a suggested item. This records consent and creates a task; it never books or charges."""
    plan = await latest_care_plan(hid)
    if not plan or not (0 <= index < len(plan["items"])):
        raise HTTPException(404, "Care plan item not found")
    item = plan["items"][index]
    key = f"{plan['id']}:{index}"
    existing = await db().home_visit_tasks.find_one({"household_id": hid, "care_key": key}, {"_id": 0})
    if existing:
        return existing
    task = {"id": C.uid(), "household_id": hid, "user_id": (await db().households.find_one({"id": hid}, {"user_id": 1}))["user_id"], "kind": "care_item", "care_key": key, "title": item["title"],
            "service_id": item.get("service_id"), "status": "customer_confirmed", "consent_at": C.now_iso(), "created_at": C.now_iso(),
            "book_link": f"/booking/{item['service_id']}" if item.get("service_id") else None}
    await db().home_visit_tasks.insert_one(dict(task))
    return task


# ------------------------------------------------------------------ recurring schedule
async def save_schedule(hid: str, user: dict, data: dict) -> dict:
    wd = sorted({int(x) for x in data.get("weekdays") or []})
    if any(x < 0 or x > 6 for x in wd):
        raise HTTPException(400, "Weekdays are 0 (Mon) to 6 (Sun)")
    sched = {"household_id": hid, "user_id": user["id"], "weekdays": wd, "time": str(data.get("time") or "")[:5], "updated_at": C.now_iso()}
    await db().home_schedules.update_one({"household_id": hid}, {"$set": sched}, upsert=True)
    await save_details(hid, {"weekdays": wd, **({"service_hours": data["time"]} if data.get("time") else {})})
    return sched


async def propose_visits(today: date | None = None) -> int:
    """Create a *proposed* visit (never a blind booking) for each active membership entitlement with visits left.
    No free slot in the window -> a scheduling task for the Home Care Desk instead."""
    today = today or C.today_ist()
    made = 0
    async for sched in db().home_schedules.find({}, {"_id": 0}):
        m = await db().memberships.find_one({"household_id": sched["household_id"], "status": "active"}, {"_id": 0})
        if not m:
            continue
        mv = await C.membership_view(m)
        for e in mv.get("entitlements") or []:
            if e.get("visits_remaining", 0) < 1:
                continue
            period_key = f"{m['id']}:{e['service_id']}:{m['end_date']}:{e.get('visits_used', 0)}"
            if await db().home_visit_tasks.find_one({"period_key": period_key, "status": {"$in": ["proposed", "needs_scheduling"]}}):
                continue
            svc = await db().services.find_one({"id": e["service_id"], "active": True}, {"_id": 0})
            if not svc:
                continue
            free = {x["date"] for x in await C.availability(svc, member=True) if x.get("slots")}
            day = L.proposed_visit_date(sched, today + timedelta(days=1), free)
            slot = None
            if day:
                slot = next((s["time"] for x in await C.availability(svc, member=True) if x["date"] == day for s in x["slots"]), None)
            task = {"id": C.uid(), "household_id": sched["household_id"], "user_id": m["user_id"], "kind": "recurring_visit", "period_key": period_key,
                    "service_id": e["service_id"], "title": e.get("name") or svc["name"], "created_at": C.now_iso(),
                    "status": "proposed" if (day and slot) else "needs_scheduling", "date": day, "slot": slot,
                    "book_link": f"/booking/{e['service_id']}"}
            await db().home_visit_tasks.insert_one(dict(task))
            made += 1
            if task["status"] == "proposed":
                await C.notify(m["user_id"], "tez_reminder", "Your next visit is ready to confirm",
                               f"We found {day} at {slot} for {task['title']}. Confirm it in My Home.", "/my-home", dedupe=f"visit:prop:{period_key}")
    return made


# ------------------------------------------------------------------ overview
async def household_state(hh: dict, *, for_admin: bool = False) -> dict:
    conf = await cfg()
    hid = hh["id"]
    today = C.today_ist()
    m = await db().memberships.find_one({"household_id": hid, "status": {"$in": ["active", "paused"]}}, {"_id": 0}, sort=[("created_at", -1)])
    m = await C.refresh_membership_status(m) if m else None
    if m and m["status"] not in ("active", "paused"):
        m = None
    mv = await C.membership_view(m) if m else None
    p = await ensure_profile(hh, m)
    e = await _entities(hid)
    assets = [_decorate_asset(a, conf, today) for a in e["assets"]]
    parts = L.parts_fraction(hh, p, e["rooms"], e["bathrooms"], e["kitchens"], e["assets"], conf)
    score = L.completion_score(parts, conf["weights"])
    tier = tier_of(m)
    insp = await current_inspection(hid)
    ent = await entitlement(hid)
    sched = await db().home_schedules.find_one({"household_id": hid}, {"_id": 0})
    recurring_required = bool((m or {}).get("entitlements"))
    has_ent = bool((m or {}).get("entitlements")) or bool(plan_home(m)) or bool(m and not (m.get("plan_snapshot") or {}).get("visits_per_cycle"))
    ready_info = L.readiness(membership=m, household=hh, parts=parts, tier=tier, inspection=insp, has_entitlements=has_ent,
                             has_recurring=bool(sched and sched.get("weekdays")), recurring_required=recurring_required,
                             service_hours=bool((p.get("details") or {}).get("service_hours") or hh.get("preferences")))
    forced = bool(p.get("ready_override"))
    ready = ready_info["ready"] or forced
    care = await latest_care_plan(hid)
    tasks = await db().home_visit_tasks.find({"household_id": hid, "status": {"$in": ["proposed", "needs_scheduling", "customer_confirmed"]}}, {"_id": 0}).to_list(30)
    upcoming = await db().bookings.find({"household_id": hid, "status": "confirmed", "date": {"$gte": today.isoformat()}}, {"_id": 0}).sort("date", 1).to_list(10)
    history = await db().bookings.find({"household_id": hid, "status": "completed"}, {"_id": 0}).sort("date", -1).to_list(20)
    out = {"household": hh, "membership": mv, "tier": tier, "profile": {**p, "score": score, "parts": parts}, "score": score,
           "steps": L.step_statuses(parts, e["rooms"], care, ready), "step_order": L.STEPS, "step_labels": L.STEP_LABELS,
           "rooms": e["rooms"], "bathrooms": e["bathrooms"], "kitchens": e["kitchens"], "assets": assets, "inspection": insp,
           "inspection_entitlement": ent, "readiness": {**ready_info, "ready": ready, "forced": forced}, "care_plan": care,
           "lifecycle": L.lifecycle((m or {}).get("status", "none"), tier, insp, ready, parts, score > 0),
           "schedule": sched, "visit_tasks": tasks, "upcoming": upcoming, "service_history": history,
           "maintenance_alerts": [a for a in assets if a["maintenance_state"] in ("overdue", "soon")],
           "setup_milestones": {"membership_purchased": bool(m), "household_created": True, "profile_started": score > 0,
                                "profile_completed": parts["basic"] >= 0.999 and parts["bathrooms"] > 0,
                                "inspection_required": tier == "gold", "inspection_scheduled": bool(insp),
                                "inspection_completed": bool(insp and insp["status"] == "completed"), "care_plan_generated": bool(care),
                                "schedule_created": bool(sched and sched.get("weekdays")), "operationally_ready": ready}}
    return out


async def mark_ready(hid: str, admin: dict, force: bool, reason: str) -> dict:
    hh = await db().households.find_one({"id": hid}, {"_id": 0})
    if not hh:
        raise HTTPException(404, "Household not found")
    st = await household_state(hh)
    if not st["readiness"]["ready"]:
        if not force or len(reason.strip()) < 5:
            raise HTTPException(422, {"message": "The household doesn't meet the readiness checklist.", "missing": st["readiness"]["missing"],
                                      "hint": "Fix the items, or force it with a reason."})
        await db().home_profiles.update_one({"household_id": hid}, {"$set": {"ready_override": {"by": admin["id"], "reason": reason[:300], "at": C.now_iso()}}})
    await C.audit(admin, "home_marked_ready", "household", hid, {"forced": force, "reason": reason[:300]})
    return await household_state(hh)


# ------------------------------------------------------------------ reminders
async def _home_notes_today(user_id: str, today: date) -> int:
    start = today.isoformat()
    return await db().notifications.count_documents({"user_id": user_id, "dedupe": {"$regex": "^home:"}, "created_at": {"$gte": start}})


async def _send(user_id: str, kind: str, key: str, title: str, body: str, cap: int, link: str = "/my-home", today: date | None = None) -> bool:
    if await db().notifications.find_one({"dedupe": f"home:{kind}:{key}"}):
        return False
    if await _home_notes_today(user_id, today or C.today_ist()) >= cap:
        return False                                  # avoid excessive notifications: wait for tomorrow's pass
    await C.notify(user_id, "tez_reminder", title, body, link, dedupe=f"home:{kind}:{key}")
    return True


async def run_home_reminders(today: date | None = None) -> int:
    conf = (await cfg())["reminders"]
    if not conf["enabled"]:
        return 0
    today = today or C.today_ist()
    types = conf["types"]
    full = await cfg()
    sent = 0
    async for m in db().memberships.find({"status": "active", "home_linked": True}, {"_id": 0}):
        hid, uid_ = m["household_id"], m["user_id"]
        hh = await db().households.find_one({"id": hid}, {"_id": 0})
        if not hh:
            continue
        age = (today - date.fromisoformat(str(m.get("start_date") or today.isoformat()))).days
        st = await household_state(hh)
        cap = int(conf["daily_cap_per_user"])
        score = st["score"]
        if types.get("onboarding_incomplete") and score == 0 and age >= conf["onboarding_after_days"]:
            sent += await _send(uid_, "onboard", hid, "Set up your home", "A few minutes now helps us care for your home better.", cap, today=today)
        elif types.get("profile_incomplete") and 0 < score < 60 and age >= conf["profile_after_days"]:
            sent += await _send(uid_, "profile", f"{hid}:{today.isocalendar()[1]}", "Finish your home profile", f"Your home profile is {score}% complete.", cap, today=today)
        insp, ent = st["inspection"], st["inspection_entitlement"]
        if types.get("inspection_not_scheduled") and st["tier"] == "gold" and ent["available"] > 0 and not insp and age >= conf["inspection_unscheduled_after_days"]:
            sent += await _send(uid_, "insp_unsched", f"{hid}:{today.isocalendar()[1]}", "Book your home inspection", "It's included with Gold. Pick a time that suits you.", cap, today=today)
        if types.get("inspection_upcoming") and insp and insp["status"] == "scheduled" and insp["date"] == (today + timedelta(days=1)).isoformat():
            sent += await _send(uid_, "insp_soon", insp["id"], "Your home inspection is tomorrow", f"Your specialist visits at {insp['slot']}.", cap, today=today)
        for a in st["assets"]:
            if types.get("asset_overdue") and a["maintenance_state"] == "overdue":
                sent += await _send(uid_, "asset_overdue", f"{a['id']}:{a['next_service_on']}", f"{a.get('label') or a['category'].replace('_', ' ').title()} service is overdue",
                                    "Open My Home to see options.", cap, today=today)
            elif types.get("asset_due") and a["maintenance_state"] == "soon":
                sent += await _send(uid_, "asset_due", f"{a['id']}:{a['next_service_on']}", f"{a.get('label') or a['category'].replace('_', ' ').title()} service is coming up",
                                    f"Suggested around {a['next_service_on']}.", cap, today=today)
        mv = st["membership"] or {}
        if types.get("visits_low") and mv.get("entitlements") and mv.get("visits_remaining", 99) <= conf["low_visits_threshold"] and mv.get("visits_remaining", 0) > 0:
            sent += await _send(uid_, "visits_low", f"{m['id']}:{m['end_date']}", "Included visits running low", f"{mv['visits_remaining']} included visit(s) left.", cap, today=today)
    del full
    return sent


# ------------------------------------------------------------------ setup
async def ensure_home_plan_drafts() -> None:
    """Create Premium and Gold as UNPUBLISHED drafts with no price. Pricing and benefits are the admin's to set and publish; nothing is hardcoded."""
    for tier, name, setup in (("premium", "Premium Membership", "self"), ("gold", "Gold Membership", "assisted")):
        if await db().plans.find_one({"home.tier": tier}):
            continue
        home = {"tier": tier, "setup_method": setup, "bathroom_scope": "per_bathroom",
                "inspection": {"included": tier == "gold", "duration_mins": 90, "reschedule_cutoff_hours": 24, "max_reschedules": 2}}
        await db().plans.insert_one({
            "id": C.uid(), "name": name, "description": "",
            "price": 0, "gst_rate": 18, "duration_days": 30, "billing_label": "month", "billing": "monthly", "commitment_months": 1,
            "visits_per_cycle": 0, "included_service_ids": [], "items": [], "complimentary": [], "benefits": [], "household_bound": True,
            "terms": "", "renewal_rule": "", "renewal_window_days": 7, "cancel_cutoff_hours": 4, "reschedule_cutoff_hours": 4,
            "home": home, "active": False, "sort": 10 if tier == "premium" else 11, "created_at": C.now_iso()})


async def ensure_home_indexes() -> None:
    from pymongo import ASCENDING
    d = db()
    await d.home_profiles.create_index([("household_id", ASCENDING)], unique=True)
    for col in ("home_rooms", "home_bathrooms", "home_kitchens", "home_assets", "home_inspections", "home_care_plans", "home_visit_tasks"):
        await d[col].create_index([("household_id", ASCENDING)])
    await d.home_schedules.create_index([("household_id", ASCENDING)], unique=True)
    await d.home_inspections.create_index([("date", ASCENDING), ("slot", ASCENDING)])
    await d.home_visit_tasks.create_index([("period_key", ASCENDING)], sparse=True)
