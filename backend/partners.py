"""Service partners: admin management, auto-assignment, and the partner's own job app (same phone + PIN login, role 'partner')."""
import re
from datetime import timedelta
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.uploads import store_image
except ModuleNotFoundError:
    from core import *  # noqa
    from uploads import store_image

partners_router = APIRouter(prefix="/api")

DEFAULT_WEEK = {str(d): {"on": d < 6, "start": "09:00", "end": "18:00"} for d in range(7)}
PUBLIC = {"_id": 0, "pin_hash": 0, "session_version": 0}


async def admin_only(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(403, "Admins only")
    return user


async def partner_only(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "partner":
        raise HTTPException(403, "Partners only")
    return user


class DayHours(BaseModel):
    on: bool = False
    start: str = "09:00"
    end: str = "18:00"


class PartnerIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mobile: str = Field(min_length=10, max_length=16)
    pin: Optional[str] = Field(default=None, pattern=r"^\d{4}$")
    photo_url: str = Field(default="", max_length=300)
    categories: List[str] = []
    weekly: Dict[str, DayHours] = {}
    leave_dates: List[str] = []
    active: bool = True


def _check_hours(weekly: Dict[str, DayHours]) -> dict:
    out = {}
    for d in map(str, range(7)):
        h = weekly.get(d) or DayHours(**DEFAULT_WEEK[d])
        if not (re.fullmatch(r"\d{2}:\d{2}", h.start) and re.fullmatch(r"\d{2}:\d{2}", h.end) and h.start < h.end):
            raise HTTPException(400, "Working hours must look like 09:00 – 18:00, with start before end")
        out[d] = h.model_dump()
    return out


def _check_dates(ds: List[str]) -> list:
    for d in ds:
        try:
            date.fromisoformat(d)
        except ValueError:
            raise HTTPException(400, f"Leave date '{d}' must be YYYY-MM-DD")
    return sorted(set(ds))


def partner_card(u: dict) -> dict:
    pp = u.get("partner") or {}
    return {"id": u["id"], "name": u["name"], "mobile": u["mobile"], "status": u.get("status"), "photo_url": pp.get("photo_url", ""),
            "categories": pp.get("categories", []), "weekly": pp.get("weekly") or DEFAULT_WEEK, "leave_dates": pp.get("leave_dates", []),
            "online": pp.get("online", True), "created_at": u.get("created_at")}


# ------------------------------------------------------------------ admin
@partners_router.get("/admin/partners")
async def list_partners(admin: dict = Depends(admin_only)):
    today = today_ist().isoformat()
    out = []
    async for u in db.users.find({"role": "partner"}, PUBLIC).sort("name", 1):
        c = partner_card(u)
        c["jobs_today"] = await db.bookings.count_documents({"assigned_to": u["id"], "date": today, "status": {"$in": ["confirmed", "in_progress", "completed"]}})
        out.append(c)
    return out


@partners_router.get("/admin/partner-categories")
async def partner_categories(admin: dict = Depends(admin_only)):
    return sorted({s.get("category") for s in await db.services.find({}, {"category": 1}).to_list(200) if s.get("category")})


@partners_router.get("/admin/partners/{pid}")
async def get_partner(pid: str, admin: dict = Depends(admin_only)):
    u = await db.users.find_one({"id": pid, "role": "partner"}, PUBLIC)
    if not u:
        raise HTTPException(404, "Partner not found")
    jobs = await db.bookings.find({"assigned_to": pid, "status": {"$in": ["confirmed", "in_progress", "completed"]},
                                   "date": {"$gte": (today_ist() - timedelta(days=7)).isoformat()}},
                                  {"_id": 0, "idempotency_key": 0}).sort([("date", 1), ("slot", 1)]).to_list(100)
    return {**partner_card(u), "jobs": jobs}


@partners_router.post("/admin/partners")
async def create_partner(body: PartnerIn, admin: dict = Depends(admin_only)):
    if not body.pin:
        raise HTTPException(400, "Set a 4-digit login PIN for the partner")
    mobile = normalize_mobile(body.mobile)
    if await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "Someone already uses this mobile number")
    u = {"id": uid(), "name": body.name.strip(), "mobile": mobile, "email": None, "pin_hash": hash_pin(body.pin), "role": "partner",
         "status": "active" if body.active else "inactive", "source": "admin", "notif_prefs": {}, "session_version": 0, "created_at": now_iso(),
         "partner": {"photo_url": body.photo_url, "categories": body.categories, "weekly": _check_hours(body.weekly),
                     "leave_dates": _check_dates(body.leave_dates), "online": True}}
    await db.users.insert_one(u)
    await audit(admin, "partner_created", "user", u["id"])
    return partner_card(u)


@partners_router.put("/admin/partners/{pid}")
async def update_partner(pid: str, body: PartnerIn, admin: dict = Depends(admin_only)):
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u:
        raise HTTPException(404, "Partner not found")
    mobile = normalize_mobile(body.mobile)
    if mobile != u["mobile"] and await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "Someone already uses this mobile number")
    upd = {"name": body.name.strip(), "mobile": mobile, "status": "active" if body.active else "inactive",
           "partner.photo_url": body.photo_url, "partner.categories": body.categories, "partner.weekly": _check_hours(body.weekly),
           "partner.leave_dates": _check_dates(body.leave_dates)}
    inc = {}
    if body.pin:
        upd["pin_hash"] = hash_pin(body.pin)
        inc = {"session_version": 1}  # new PIN signs the partner out everywhere
    if not body.active:
        inc = {"session_version": 1}
    await db.users.update_one({"id": pid}, {"$set": upd, **({"$inc": inc} if inc else {})})
    await audit(admin, "partner_updated", "user", pid, {"pin_reset": bool(body.pin)})
    return partner_card(await db.users.find_one({"id": pid}, PUBLIC))


@partners_router.get("/admin/bookings/{bid}/partners")
async def booking_partners(bid: str, admin: dict = Depends(admin_only)):
    """Partners for the booking's category, marking who is free at its time."""
    b = await db.bookings.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    svc = await db.services.find_one({"id": b["service_id"]}, {"_id": 0}) or {}
    free = {p["id"] for p in await free_partners(svc, b["date"], b["slot"], bid)}
    out = [partner_card(u) | {"free": u["id"] in free} async for u in db.users.find({"role": "partner", "status": "active"}, PUBLIC)]
    out.sort(key=lambda p: (svc.get("category") not in p["categories"], not p["free"], p["name"]))
    return out


async def free_partners(svc: dict, ds: str, t: str, exclude: str) -> list:
    found, seen = [], set()
    while True:
        p = await pick_partner(svc, ds, t, exclude, skip=seen)
        if not p:
            return found
        found.append(p)
        seen.add(p["id"])


async def assign(b: dict, partner: dict | None, by: str) -> None:
    upd = {"assigned_to": partner["id"] if partner else "", "assigned_name": partner["name"] if partner else "",
           "assigned_photo": (partner.get("partner") or {}).get("photo_url", "") if partner else "", "progress": "assigned" if partner else ""}
    await db.bookings.update_one({"id": b["id"]}, {"$set": upd, "$push": {"history": {"at": now_iso(), "event": f"assigned to {upd['assigned_name'] or 'nobody'} ({by})"}}})
    if partner:
        await notify(partner["id"], "booking_update", "New job assigned",
                     f"{b['service_name']} on {b['date']} at {b['slot']} · {b.get('household_snapshot', {}).get('locality', '')}", "/partner")


async def recheck_assignment(bid: str) -> None:
    """After a reschedule: keep the partner if they can still do the new time, otherwise pick another free one (or leave unassigned)."""
    b = await db.bookings.find_one({"id": bid}, {"_id": 0})
    if not b or b["status"] != "confirmed":
        return
    svc = await db.services.find_one({"id": b["service_id"]}, {"_id": 0}) or {}
    old = b.get("assigned_to")
    if old:
        if old in {p["id"] for p in await free_partners(svc, b["date"], b["slot"], bid)}:
            await db.bookings.update_one({"id": bid}, {"$set": {"progress": "assigned"}})  # new day: start the steps again
            await notify(old, "booking_update", "Job rescheduled", f"{b['service_name']} is now on {b['date']} at {b['slot']}", "/partner")
            return
        await notify(old, "booking_update", "Job reassigned", f"{b['service_name']} ({b['code']}) was moved to a time you're not available, so it was reassigned.", "/partner")
    await assign(b, await pick_partner(svc, b["date"], b["slot"], bid), "auto after reschedule")


async def auto_assign(b: dict) -> None:
    if b.get("assigned_to"):
        return
    svc = await db.services.find_one({"id": b["service_id"]}, {"_id": 0}) or {}
    p = await pick_partner(svc, b["date"], b["slot"], b["id"])
    if p:
        await assign(b, p, "auto")


# ------------------------------------------------------------------ partner app
@partners_router.get("/partner/me")
async def partner_me(user: dict = Depends(partner_only)):
    return partner_card(user)


class OnlineIn(BaseModel):
    online: bool


@partners_router.put("/partner/online")
async def set_online(body: OnlineIn, user: dict = Depends(partner_only)):
    await db.users.update_one({"id": user["id"]}, {"$set": {"partner.online": body.online}})
    return {"online": body.online}


def job_view(b: dict) -> dict:
    h = b.get("household_snapshot") or {}
    return {k: b.get(k) for k in ("id", "code", "service_name", "date", "slot", "duration_mins", "status", "progress", "customer_name",
                                  "customer_mobile", "notes", "lines", "photos")} | {
        "address": ", ".join(x for x in (h.get("flat"), h.get("society"), h.get("address"), h.get("locality"), h.get("city"), h.get("pincode")) if x),
        "access_instructions": h.get("access_instructions", ""), "preferences": h.get("preferences", "")}


@partners_router.get("/partner/jobs")
async def partner_jobs(user: dict = Depends(partner_only)):
    today = today_ist().isoformat()
    jobs = await db.bookings.find({"assigned_to": user["id"], "status": {"$in": ["confirmed", "in_progress", "completed"]},
                                   "date": {"$gte": (today_ist() - timedelta(days=7)).isoformat()}}, {"_id": 0}).sort([("date", 1), ("slot", 1)]).to_list(200)
    v = [job_view(b) for b in jobs]
    return {"today": [j for j in v if j["date"] == today], "upcoming": [j for j in v if j["date"] > today],
            "recent": [j for j in reversed(v) if j["date"] < today][:20]}


async def my_job(bid: str, user: dict) -> dict:
    b = await db.bookings.find_one({"id": bid, "assigned_to": user["id"]}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Job not found")
    return b


class ProgressIn(BaseModel):
    step: Literal["on_the_way", "started", "completed"]


STEP_ORDER = ["assigned", "on_the_way", "started", "completed"]
STEP_MSG = {"on_the_way": ("Your TezHelp partner is on the way", "{name} is heading to your home for {svc}."),
            "started": ("Your visit has started", "{name} has started {svc}."),
            "completed": ("Your visit is complete", "{svc} is done. Thank you for choosing TezHelp — rate your visit in the app.")}


@partners_router.post("/partner/jobs/{bid}/progress")
async def job_progress(bid: str, body: ProgressIn, user: dict = Depends(partner_only)):
    b = await my_job(bid, user)
    if b["status"] not in ("confirmed", "in_progress"):
        raise HTTPException(400, "This job is no longer open")
    cur = b.get("progress") or "assigned"
    cur = cur if cur in STEP_ORDER else "assigned"
    if STEP_ORDER.index(body.step) != STEP_ORDER.index(cur) + 1:
        raise HTTPException(400, "This step is already done" if STEP_ORDER.index(body.step) <= STEP_ORDER.index(cur) else "Please complete the previous step first")
    if b["date"] > today_ist().isoformat():
        raise HTTPException(400, "You can update this job only on its day")
    upd = {"progress": body.step, f"{body.step}_at": now_iso()}
    if body.step == "started":
        upd["status"] = "in_progress"
    if body.step == "completed":
        upd.update({"status": "completed", "completed_at": now_iso()})
    await db.bookings.update_one({"id": bid}, {"$set": upd, "$push": {"history": {"at": now_iso(), "event": f"{body.step.replace('_', ' ')} (partner {user['name']})"}}})
    title, msg = STEP_MSG[body.step]
    await notify(b["user_id"], "booking_update", title, msg.format(name=user["name"].split(" ")[0], svc=b["service_name"]), f"/bookings/{bid}",
                 dedupe=f"progress:{bid}:{body.step}")
    return job_view(await db.bookings.find_one({"id": bid}, {"_id": 0}))


@partners_router.post("/partner/jobs/{bid}/photos")
async def job_photo(bid: str, kind: Literal["before", "after"] = "before", file: UploadFile = File(...), user: dict = Depends(partner_only)):
    b = await my_job(bid, user)
    if len(b.get("photos") or []) >= 12:
        raise HTTPException(400, "Up to 12 photos per job")
    r = await store_image(file, user, "photo")
    photo = {"kind": kind, "url": r["url"], "at": now_iso()}
    await db.bookings.update_one({"id": bid}, {"$push": {"photos": photo}})
    return photo
