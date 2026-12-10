"""Service partners: admin management, auto-assignment, and the partner's own job app (same phone + PIN login, role 'partner')."""
import re
from datetime import timedelta
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.core import _overlaps, _buffer, _num
    from backend import contact as C
    from backend.uploads import store_image
    from backend.site_otp import verify_start_code
except ModuleNotFoundError:
    from core import *  # noqa
    from core import _overlaps, _buffer, _num
    import contact as C
    from uploads import store_image
    from site_otp import verify_start_code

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


class VendorIn(BaseModel):
    """A service business TezHelp has vetted. Gets quote requests for things the membership does not cover."""
    business_name: str = Field(default="", max_length=120)
    contact_person: str = Field(default="", max_length=80)
    gst_no: str = Field(default="", max_length=20)
    pan_no: str = Field(default="", max_length=12)
    address: str = Field(default="", max_length=300)
    service_areas: List[str] = []
    about: str = Field(default="", max_length=600)
    years_in_business: int = Field(default=0, ge=0, le=80)
    commission_pct: float = Field(default=15, ge=0, le=60)
    checks: Dict[str, bool] = {}
    verification_notes: str = Field(default="", max_length=500)
    verified: bool = False


VENDOR_CHECKS = {"identity": "Owner ID checked", "business": "GST / business registration seen", "address": "Premises or address verified",
                 "references": "Customer references called", "licence": "Trade licence / certification seen", "insurance": "Insurance or warranty terms agreed"}


def _slug(c: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", c.strip().lower()).strip("_")


def _vendor_doc(v: VendorIn, old: Optional[dict] = None, admin: Optional[dict] = None) -> dict:
    old = old or {}
    checks = {k: bool(v.checks.get(k)) for k in VENDOR_CHECKS}
    was = (old.get("verification") or {})
    verified = bool(v.verified)
    if verified and not v.business_name.strip():
        raise HTTPException(400, "Add the business name before verifying the vendor")
    if verified and not all(checks.values()):
        raise HTTPException(400, "Tick every verification check before marking the vendor verified")
    return {"business_name": v.business_name.strip(), "contact_person": v.contact_person.strip(), "gst_no": v.gst_no.strip().upper(),
            "pan_no": v.pan_no.strip().upper(), "address": v.address.strip(), "service_areas": [a.strip() for a in v.service_areas if a.strip()],
            "about": v.about.strip(), "years_in_business": v.years_in_business, "commission_pct": v.commission_pct,
            "verification": {"status": "verified" if verified else "pending", "checks": checks, "notes": v.verification_notes.strip(),
                             "verified_at": (was.get("verified_at") if was.get("status") == "verified" and verified else now_iso() if verified else None),
                             "verified_by": (was.get("verified_by") if was.get("status") == "verified" and verified else (admin or {}).get("name") if verified else None)}}


class ServiceRate(BaseModel):
    per_visit: float = Field(default=0, ge=0, le=100000)
    per_unit: float = Field(default=0, ge=0, le=100000)


class PartnerIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mobile: str = Field(min_length=10, max_length=16)
    pin: Optional[str] = Field(default=None, pattern=r"^\d{4}$")
    photo_url: str = Field(default="", max_length=300)
    categories: List[str] = []
    weekly: Dict[str, DayHours] = {}
    leave_dates: List[str] = []
    areas: List[str] = []                                           # localities or pincodes they like to work in (humans): a small boost when picking
    active: bool = True
    type: Literal["human", "vendor"] = "human"
    engagement: Literal["full_time", "part_time"] = "full_time"  # humans: direct relationship with TezHelp
    pay_per_job: float = Field(default=0, ge=0, le=100000)          # part-time humans only: paid per completed job
    pay_by_category: Dict[str, float] = {}                          # optional different rate for a service category
    pay_by_service: Dict[str, "ServiceRate"] = {}                   # part-time: per service, a rate per visit and a rate per unit
    salary_monthly: float = Field(default=0, ge=0, le=1_000_000)    # full-time humans: monthly salary, saved as a recurring expense (no GST)
    working_days: int = Field(default=26, ge=1, le=31)              # the month's working days; per-day rate = salary / this (26 = 4 days off)
    tds_pct: float = Field(default=0, ge=0, le=30)                  # optional TDS withheld from the salary
    salary_start: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    vendor: Optional[VendorIn] = None


def _sal():
    try:
        from backend import partner_salary as m
    except ModuleNotFoundError:
        import partner_salary as m
    return m


def _pp():
    try:
        from backend import partner_pay as m
    except ModuleNotFoundError:
        import partner_pay as m
    return m


def clean_pay(per_job, by_category, categories, by_service=None, service_ids=None):
    return _pp().clean_pay(per_job, by_category, categories, by_service, service_ids)


async def _pay_doc(body) -> dict:
    """Validate and clean a part-time partner's pay: at least a default rate or one service rate, services must be ones in the partner's categories."""
    ids = {s["id"] async for s in db.services.find({"category": {"$in": list(body.categories)}}, {"id": 1})}
    pay = clean_pay(body.pay_per_job, body.pay_by_category, body.categories, body.pay_by_service, ids)
    if pay["per_job"] <= 0 and not pay["by_service"]:
        raise HTTPException(400, "Set the pay for a part-time partner: a rate per job, or a per-visit / per-unit rate for their services")
    return pay


async def plan_cost(b, partner):
    await _pp().plan_cost(b, partner)


async def record_job_pay(b, partner):
    await _pp().record_job_pay(b, partner)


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


def _clean_areas(areas: List[str]) -> List[str]:
    return sorted({a.strip().lower()[:60] for a in areas if a and a.strip()})[:40]


LANGUAGES = ("en", "hi", "hinglish")          # English, Hindi (Devanagari), Hinglish (Hindi in English letters): the languages the partner app is shown in


def partner_card(u: dict) -> dict:
    pp = u.get("partner") or {}
    return {"id": u["id"], "name": u["name"], "mobile": u["mobile"], "status": u.get("status"), "photo_url": pp.get("photo_url", ""),
            "categories": pp.get("categories", []), "weekly": pp.get("weekly") or DEFAULT_WEEK, "leave_dates": pp.get("leave_dates", []), "areas": pp.get("areas", []),
            "online": pp.get("online", True), "created_at": u.get("created_at"), "type": pp.get("type", "human"),
            "engagement": pp.get("engagement", "full_time"), "pay": pp.get("pay") or {"per_job": 0, "by_category": {}, "by_service": {}}, "salary": pp.get("salary"),
            "language": pp.get("language") if pp.get("language") in LANGUAGES else None,        # None until they choose one
            "shows_earnings": pp.get("type", "human") == "human" and pp.get("engagement", "full_time") in ("part_time", "full_time"), "vendor": pp.get("vendor"), "vendor_id": pp.get("vendor_id"), "ban": pp.get("ban")}


# ------------------------------------------------------------------ admin
@partners_router.get("/admin/partners")
async def list_partners(type: str = "", admin: dict = Depends(admin_only)):
    today = today_ist().isoformat()
    out = []
    q = {"role": "partner"}
    if type in ("vendor", "crew"):
        q["partner.type"] = type
    elif type == "human":
        q["partner.type"] = {"$nin": ["vendor", "crew"]}
    async for u in db.users.find(q, PUBLIC).sort("name", 1):
        c = partner_card(u)
        if c["type"] == "vendor":
            c["open_leads"] = await db.vendor_leads.count_documents({"vendor_id": u["id"], "status": {"$in": ["open", "quoted", "won"]}})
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
    extra = {}
    pp = u.get("partner") or {}
    if pp.get("type") == "crew":
        vu = await db.users.find_one({"id": pp.get("vendor_id")}, {"_id": 0, "name": 1, "partner.vendor.business_name": 1}) or {}
        extra["vendor_name"] = ((vu.get("partner") or {}).get("vendor") or {}).get("business_name") or vu.get("name")
        extra["leads"] = await db.vendor_leads.find({"crew_id": pid}, {"_id": 0, "id": 1, "request_id": 1, "status": 1, "progress": 1, "booking_code": 1, "schedule": 1}).sort("awarded_at", -1).to_list(50)
    return {**partner_card(u), "jobs": jobs, **extra}


@partners_router.post("/admin/partners")
async def create_partner(body: PartnerIn, admin: dict = Depends(admin_only)):
    if not body.pin:
        raise HTTPException(400, "Set a 4-digit login PIN for the partner")
    if body.type == "vendor" and not (body.vendor and body.vendor.business_name.strip()):
        raise HTTPException(400, "Enter the vendor's business name")
    mobile = normalize_mobile(body.mobile)
    if await db.blacklist.find_one({"mobile": mobile}):
        raise HTTPException(403, "This number is blacklisted. Remove it from the blacklist before adding it again.")
    if await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "Someone already uses this mobile number")
    u = {"id": uid(), "name": body.name.strip(), "mobile": mobile, "email": None, "pin_hash": hash_pin(body.pin), "role": "partner",
         "status": "active" if body.active else "inactive", "source": "admin", "notif_prefs": {}, "session_version": 0, "created_at": now_iso(),
         "partner": {"photo_url": body.photo_url, "categories": body.categories, "weekly": _check_hours(body.weekly),
                     "leave_dates": _check_dates(body.leave_dates), "areas": _clean_areas(body.areas), "online": True, "type": body.type, "engagement": body.engagement}}
    if body.type == "vendor":
        u["partner"].update({"categories": sorted({_slug(c) for c in body.categories if _slug(c)}), "vendor": _vendor_doc(body.vendor, None, admin)})
    elif body.engagement == "part_time":
        u["partner"]["pay"] = await _pay_doc(body)
    else:                                                                # full-time human: on a monthly salary
        if body.salary_monthly <= 0:
            raise HTTPException(400, "Set the monthly salary for a full-time partner")
        u["partner"]["salary"] = _sal().clean_salary(body.salary_monthly, body.working_days, body.tds_pct, body.salary_start)
    await db.users.insert_one(u)
    await _sal().sync(u["id"], admin)
    await audit(admin, "partner_created", "user", u["id"])
    return partner_card(u)


@partners_router.put("/admin/partners/{pid}")
async def update_partner(pid: str, body: PartnerIn, admin: dict = Depends(admin_only)):
    u = await db.users.find_one({"id": pid, "role": "partner"})
    if not u:
        raise HTTPException(404, "Partner not found")
    if u["status"] == "banned":
        raise HTTPException(409, "This partner is banned. Restore them first.")
    mobile = normalize_mobile(body.mobile)
    if mobile != u["mobile"] and await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "Someone already uses this mobile number")
    kind = (u.get("partner") or {}).get("type", "human")
    if body.type != kind:
        raise HTTPException(400, "A partner's type can't be changed. Create a new one instead.")
    upd = {"name": body.name.strip(), "mobile": mobile, "status": "active" if body.active else "inactive",
           "partner.photo_url": body.photo_url, "partner.categories": body.categories, "partner.weekly": _check_hours(body.weekly),
           "partner.leave_dates": _check_dates(body.leave_dates), "partner.areas": _clean_areas(body.areas)}
    if kind == "vendor":
        if not (body.vendor and body.vendor.business_name.strip()):
            raise HTTPException(400, "Enter the vendor's business name")
        upd["partner.categories"] = sorted({_slug(c) for c in body.categories if _slug(c)})
        upd["partner.vendor"] = _vendor_doc(body.vendor, (u.get("partner") or {}).get("vendor"), admin)
    else:
        upd["partner.engagement"] = body.engagement
        if body.engagement == "part_time":
            upd["partner.pay"] = await _pay_doc(body)
        else:
            upd["partner.pay"] = {"per_job": 0, "by_category": {}, "by_service": {}}          # full-time is on salary: no per-job pay (jobs already earned keep their pay)
            old = (u.get("partner") or {}).get("salary")
            if body.salary_monthly > 0:
                upd["partner.salary"] = _sal().clean_salary(body.salary_monthly, body.working_days, body.tds_pct, (old or {}).get("start_date") or body.salary_start)
            elif old:
                raise HTTPException(400, "The monthly salary can't be blank. To stop it, make the partner inactive.")
    inc = {}
    if body.pin:
        upd["pin_hash"] = hash_pin(body.pin)
        inc = {"session_version": 1}  # new PIN signs the partner out everywhere
    if not body.active:
        inc = {"session_version": 1}
    await db.users.update_one({"id": pid}, {"$set": upd, **({"$inc": inc} if inc else {}), **({"$unset": {"partner.salary": ""}} if kind != "vendor" and body.engagement == "part_time" else {})})
    if kind != "vendor":
        await _sal().sync(pid, admin)
        await _watch(pid)                                  # leave, hours or status changed: look at the jobs they already hold
    await audit(admin, "partner_updated", "user", pid, {"pin_reset": bool(body.pin)})
    return partner_card(await db.users.find_one({"id": pid}, PUBLIC))


@partners_router.get("/admin/bookings/{bid}/partners")
async def booking_partners(bid: str, admin: dict = Depends(admin_only)):
    """Partners for the booking's category, marking who is free at its time."""
    b = await db.bookings.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    svc = await db.services.find_one({"id": b["service_id"]}, {"_id": 0}) or {}
    free = {p["id"] for p in await free_partners(svc, b["date"], b["slot"], bid, place_of(b), is_member_booking(b))}
    out = [partner_card(u) | {"free": u["id"] in free} async for u in db.users.find({"role": "partner", "status": "active", "partner.type": {"$nin": ["vendor", "crew"]}}, PUBLIC)]
    out.sort(key=lambda p: (svc.get("category") not in p["categories"], not p["free"], p["name"]))
    return out


async def _watch(pid: str) -> None:
    """Re-check this partner's upcoming jobs right away. Never lets a failure here break the change that triggered it."""
    try:
        try:
            from backend.capacity_watch import risk_scan
        except ModuleNotFoundError:
            from capacity_watch import risk_scan
        await risk_scan(partner_id=pid)
    except Exception as e:  # noqa: BLE001
        import logging
        logging.getLogger("partners").error(f"risk scan for {pid} failed: {e}")


async def free_partners(svc: dict, ds: str, t: str, exclude: str, where: tuple | None = None, member: bool = False) -> list:
    found, seen = [], set()
    while True:
        p = await pick_partner(svc, ds, t, exclude, skip=seen, where=where, member=member)
        if not p:
            return found
        found.append(p)
        seen.add(p["id"])


async def assign(b: dict, partner: dict | None, by: str, expect_old: str | None = None) -> bool:
    """Give a booking to a partner (or take it off them). A new partner has to accept; flags from the old assignment are cleared.
    With `expect_old` the change only applies if the booking is still held by that partner, so two people can't both swap it."""
    upd = {"assigned_to": partner["id"] if partner else "", "assigned_name": partner["name"] if partner else "",
           "assigned_photo": (partner.get("partner") or {}).get("photo_url", "") if partner else "", "progress": "assigned" if partner else "",
           "partner_ack": {"status": "pending", "asked_at": now_iso()} if partner else None, "needs_admin": False}
    flt: dict = {"id": b["id"]}
    if expect_old is not None:
        flt.update({"assigned_to": expect_old, "status": "confirmed"})
    res = await db.bookings.update_one(flt, {"$set": upd, "$unset": {"palerts": "", "at_risk": ""}, "$push": {"history": {"at": now_iso(), "event": f"assigned to {upd['assigned_name'] or 'nobody'} ({by})"}}})
    if not res.modified_count:
        return False
    await plan_cost(b, partner)                         # the booking now shows what this partner will cost TezHelp
    if partner:
        await notify(partner["id"], "booking_update", "New job assigned",
                     f"{b['service_name']} on {b['date']} at {b['slot']} · {b.get('household_snapshot', {}).get('locality', '')}. Please accept it.", "/partner")
    return True


async def recheck_assignment(bid: str) -> None:
    """After a reschedule: keep the partner if they can still do the new time, otherwise pick another free one (or leave unassigned)."""
    b = await db.bookings.find_one({"id": bid}, {"_id": 0})
    if not b or b["status"] != "confirmed":
        return
    svc = await db.services.find_one({"id": b["service_id"]}, {"_id": 0}) or {}
    old = b.get("assigned_to")
    if old:
        if old in {p["id"] for p in await free_partners(svc, b["date"], b["slot"], bid, place_of(b), is_member_booking(b))}:
            await db.bookings.update_one({"id": bid}, {"$set": {"progress": "assigned"}})  # new day: start the steps again
            await notify(old, "booking_update", "Job rescheduled", f"{b['service_name']} is now on {b['date']} at {b['slot']}", "/partner")
            return
        await notify(old, "booking_update", "Job reassigned", f"{b['service_name']} ({b['code']}) was moved to a time you're not available, so it was reassigned.", "/partner")
    p = await pick_partner(svc, b["date"], b["slot"], bid, where=place_of(b), member=is_member_booking(b))
    if not p and is_member_booking(b):
        p = await make_room_for_member(b, svc)
    await assign(b, p, "auto after reschedule")
    if not p:
        await db.bookings.update_one({"id": bid}, {"$set": {"needs_admin": True, "needs_admin_reason": "Rescheduled, but no partner is free at the new time. Assign one or move the booking"}})


async def _tell_admins(title: str, msg: str, link: str) -> None:
    async for a in db.users.find({"role": "admin", "status": "active"}, {"id": 1}):
        await notify(a["id"], "admin_alert", title, msg, link)


async def make_room_for_member(b: dict, svc: dict) -> dict | None:
    """A member visit must never go without a partner. When nobody is free, find a partner who is only blocked by a regular customer's job that can be
    done by someone else at the same time; move that job to the other partner (same time, so the customer notices nothing) and give the member this partner.
    Jobs that have started, or belong to other members, are never moved. Returns the partner to use, or None when no room can be made."""
    ds, t, dur = b["date"], b["slot"], int(b.get("duration_mins") or 60)
    cfg = await get_settings()
    buf = _buffer(cfg)
    free = await pick_partner(svc, ds, t, b["id"], set(), where=place_of(b), member=True)
    if free:
        return free
    pool = await category_partners(svc.get("category") or "")
    stopped = await blocked_part_timers([p["id"] for p in pool if is_part_timer(p)], cfg)
    day = [x async for x in db.bookings.find({"date": ds, "id": {"$ne": b["id"]}, **active_booking_filter()}, {"_id": 0})]
    for p in sorted(pool, key=lambda p: (is_part_timer(p), p["name"])):                 # reliable (full-time) partners first
        if p["id"] in stopped or not partner_works(p, ds, t, dur) or not part_timer_ok(p, ds, t, cfg):
            continue
        clash = [x for x in day if x.get("assigned_to") == p["id"] and _overlaps(x, t, dur, buf)]
        if len(clash) != 1:
            continue                                                                   # too many jobs in the way (none in the way would have been found above)
        x = clash[0]
        if x.get("status") != "confirmed" or (x.get("progress") or "assigned") != "assigned" or is_member_booking(x):
            continue
        xsvc = await db.services.find_one({"id": x["service_id"]}, {"_id": 0}) or {}
        other = await pick_partner(xsvc, x["date"], x["slot"], x["id"], {p["id"]}, where=place_of(x), member=False)
        if other and await assign(x, other, "moved to make room for a member visit", expect_old=p["id"]):
            await notify(p["id"], "booking_update", "Job reassigned", f"{x['service_name']} ({x['code']}) was moved to another partner so you can take a member visit.", "/partner")
            b["made_room"] = True
            return await db.users.find_one({"id": p["id"]}, {"_id": 0, "pin_hash": 0})
    return None


async def ack_scan(now_dt=None) -> int:
    """A part-timer who has not accepted a job after the configured time loses it to the next best partner. Counts as a missed reply against them.
    Full-time partners are not timed out. When nobody else is free the job stays with them and waits."""
    cfg = await get_settings()
    mins = int(_num(cfg, "part_time_accept_mins", 30, 0, 1440))
    if not mins:
        return 0
    cutoff = ((now_dt or now()) - timedelta(minutes=mins)).isoformat()
    moved = 0
    async for b in db.bookings.find({"status": "confirmed", "partner_ack.status": "pending", "partner_ack.asked_at": {"$lt": cutoff},
                                     "date": {"$gte": today_ist().isoformat()}, "assigned_to": {"$nin": ["", None]}}, {"_id": 0}):
        u = await db.users.find_one({"id": b["assigned_to"]}, {"_id": 0, "pin_hash": 0})
        if not u or not is_part_timer(u) or (b.get("progress") or "assigned") != "assigned":
            continue
        svc = await db.services.find_one({"id": b["service_id"]}, {"_id": 0}) or {}
        member = is_member_booking(b)
        p = await pick_partner(svc, b["date"], b["slot"], b["id"], {u["id"]} | set(b.get("declined_by") or []), where=place_of(b), member=member)
        if not p and member:
            p = await make_room_for_member(b, svc)
        if p and p["id"] != u["id"] and await assign(b, p, f"no reply from {u['name']} in {mins} min", expect_old=u["id"]):
            await db.bookings.update_one({"id": b["id"]}, {"$addToSet": {"declined_by": u["id"]}})
            await notify(u["id"], "booking_update", "Job reassigned", f"{b['service_name']} ({b['code']}) was given to another partner because it wasn't accepted in time.", "/partner")
            moved += 1
    return moved


async def auto_assign(b: dict) -> None:
    """On confirmation: a booking that already holds a partner (reserved when it was made) hands the job to them; otherwise find one now."""
    svc = await db.services.find_one({"id": b["service_id"]}, {"_id": 0}) or {}
    if b.get("assigned_to"):
        if not b.get("reserved"):
            return
        u = await db.users.find_one({"id": b["assigned_to"]}, {"_id": 0, "pin_hash": 0})
        pp = (u or {}).get("partner") or {}
        if u and u.get("status") == "active" and b["date"] not in (pp.get("leave_dates") or []):
            res = await db.bookings.update_one({"id": b["id"], "reserved": True},
                                               {"$set": {"progress": "assigned", "partner_ack": {"status": "pending", "asked_at": now_iso()}, "needs_admin": False},
                                                "$unset": {"reserved": ""}, "$push": {"history": {"at": now_iso(), "event": f"assigned to {u['name']} (held at booking)"}}})
            if res.modified_count:
                await plan_cost(b, u)
                await notify(u["id"], "booking_update", "New job assigned",
                             f"{b['service_name']} on {b['date']} at {b['slot']} · {b.get('household_snapshot', {}).get('locality', '')}. Please accept it.", "/partner")
            return
        lost = b["assigned_to"]                                   # they left between the hold and the payment: find someone else
        await db.bookings.update_one({"id": b["id"]}, {"$set": {"assigned_to": "", "assigned_name": "", "assigned_photo": "", "progress": ""}, "$unset": {"reserved": "", "partner_cost_plan": ""}})
        b = {**b, "assigned_to": ""}
        p = await pick_partner(svc, b["date"], b["slot"], b["id"], {lost}, where=place_of(b), member=is_member_booking(b))
    else:
        p = await pick_partner(svc, b["date"], b["slot"], b["id"], where=place_of(b), member=is_member_booking(b))
    if not p and is_member_booking(b):
        p = await make_room_for_member(b, svc)                     # members first: free a partner by moving a regular customer's job to someone else
    if p:
        await assign(b, p, "auto" if not b.get("made_room") else "auto (made room for a member)")
    else:                                                          # paid but nobody free: tell the admin now, not on the day
        member = is_member_booking(b)
        await db.bookings.update_one({"id": b["id"], "assigned_to": ""}, {"$set": {"needs_admin": True, "needs_admin_reason": ("MEMBER – ASSIGN NOW: " if member else "") + "Confirmed, but no partner was free. Assign one or move the booking"}})
        if member:
            await _tell_admins("Member booking has no partner", f"{b['service_name']} on {b['date']} at {b['slot']} ({b['code']}) is a member visit and no partner is free, even after moving other jobs. Please assign someone now.", f"/admin/booking/{b['id']}")


# ------------------------------------------------------------------ partner app
@partners_router.get("/partner/me")
async def partner_me(user: dict = Depends(partner_only)):
    card = partner_card(user)
    cid = user.get("client_id")
    if cid:                                                    # staff an office added themselves: no jobs, earnings or availability
        c = await db.b2b_clients.find_one({"id": cid}, {"_id": 0, "name": 1}) or {}
        card = {**card, "employer": "office", "client_name": c.get("name", ""), "shows_earnings": False}
    else:
        card = {**card, "employer": "tezhelp", "client_name": ""}
    return card


class OnlineIn(BaseModel):
    online: bool


@partners_router.put("/partner/online")
async def set_online(body: OnlineIn, user: dict = Depends(partner_only)):
    await db.users.update_one({"id": user["id"]}, {"$set": {"partner.online": body.online}})
    if not body.online:
        await _watch(user["id"])
    return {"online": body.online}


class LanguageIn(BaseModel):
    language: str


@partners_router.put("/partner/language")
async def set_language(body: LanguageIn, user: dict = Depends(partner_only)):
    """The language this partner (or crew member) sees the app in. Saved on the account so it follows them to a new phone."""
    if body.language not in LANGUAGES:
        raise HTTPException(400, "Choose English, Hindi or Hinglish")
    await db.users.update_one({"id": user["id"]}, {"$set": {"partner.language": body.language}})
    return {"language": body.language}


def job_view(b: dict, partner: dict | None = None) -> dict:
    h = b.get("household_snapshot") or {}
    done = b.get("status") == "completed"
    out = {k: b.get(k) for k in ("id", "code", "service_name", "date", "slot", "duration_mins", "status", "progress", "notes", "lines", "photos")}
    out |= C.customer_block(b.get("customer_name"), b.get("customer_mobile"), h, done)
    out |= {"ack": ((b.get("partner_ack") or {}).get("status") or "accepted") if b.get("assigned_to") else None,       # jobs assigned before acceptance existed count as accepted
            "can_decline": b.get("status") == "confirmed" and (b.get("progress") or "assigned") == "assigned",
            "otp_locked": int((b.get("site_otp") or {}).get("attempts", 0)) >= 5}
    if done:
        out["breakup"] = C.booking_breakup(b.get("lines"))
    if (b.get("partner_pay") or {}).get("amount"):        # job pay (part-time) or the per-unit incentive (full-time)
        out["pay"] = b["partner_pay"]["amount"]
    pp = (partner or {}).get("partner") or {}
    per_unit = float(b.get("incentive_per_unit") or 0) if partner and pp.get("type", "human") == "human" and pp.get("engagement", "full_time") == "full_time" else 0
    if per_unit > 0:                                      # what this job earns a full-time partner on top of salary, shown before and after the job
        n = sum(int(l.get("qty") or 0) for l in (b.get("lines") or []) if l.get("kind") in ("service", "extra_units"))
        out["incentive"] = {"per_unit": per_unit, "units": n, "amount": round(per_unit * n, 2)}
    return out


@partners_router.get("/partner/jobs")
async def partner_jobs(user: dict = Depends(partner_only)):
    if (user.get("partner") or {}).get("type") == "crew":      # crew run their vendor's jobs, shown in the same shape
        try:
            from backend.crew_jobs import jobs_for
        except ModuleNotFoundError:
            from crew_jobs import jobs_for
        return await jobs_for(user)
    today = today_ist().isoformat()
    jobs = await db.bookings.find({"assigned_to": user["id"], "status": {"$in": ["confirmed", "in_progress", "completed"]},
                                   "date": {"$gte": (today_ist() - timedelta(days=7)).isoformat()}}, {"_id": 0}).sort([("date", 1), ("slot", 1)]).to_list(200)
    ids = [b["id"] for b in jobs]
    xs: dict = {}
    async for x in db.booking_extras.find({"booking_id": {"$in": ids}}, {"_id": 0}).sort("created_at", 1):
        xs.setdefault(x["booking_id"], []).append(x)
    rv = {r["booking_id"]: r async for r in db.reviews.find({"booking_id": {"$in": ids}}, {"_id": 0, "booking_id": 1, "rating": 1, "comment": 1})}
    v = [job_view(b, user) | {"extras": xs.get(b["id"], []), "review": rv.get(b["id"])} for b in jobs]
    return {"today": [j for j in v if j["date"] == today], "upcoming": [j for j in v if j["date"] > today],
            "recent": [j for j in reversed(v) if j["date"] < today][:20]}


async def my_job(bid: str, user: dict) -> dict:
    b = await db.bookings.find_one({"id": bid, "assigned_to": user["id"]}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Job not found")
    return b


class ProgressIn(BaseModel):
    step: Literal["on_the_way", "arrived", "started", "completed"]
    otp: Optional[str] = Field(default=None, max_length=8)      # the customer's start code, needed to start


STEP_ORDER = ["assigned", "on_the_way", "arrived", "started", "completed"]
STEP_MSG = {"on_the_way": ("Your TezHelp partner is on the way", "{name} is heading to your home for {svc}."),
            "arrived": ("Your TezHelp partner has arrived", "{name} is at your door for {svc}. Share your start code to begin."),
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
    photos = b.get("photos") or []
    if body.step == "started":
        if not any(p.get("kind") == "before" for p in photos):
            raise HTTPException(400, "Add a before photo first")
        await verify_start_code(b, body.otp, user["name"])
    if body.step == "completed":
        if not any(p.get("kind") == "after" for p in photos):
            raise HTTPException(400, "Add an after photo first")
        if await db.booking_extras.count_documents({"booking_id": bid, "status": {"$in": ["pending_admin", "pending_customer"]}}):
            raise HTTPException(400, "Extra work is still waiting for approval. Cancel it or wait for the customer before you finish.")
    upd = {"progress": body.step, f"{body.step}_at": now_iso()}
    if body.step == "started":
        upd["status"] = "in_progress"
    if body.step == "completed":
        upd.update({"status": "completed", "completed_at": now_iso()})
    await db.bookings.update_one({"id": bid}, {"$set": upd, "$push": {"history": {"at": now_iso(), "event": f"{body.step.replace('_', ' ')} (partner {user['name']})"}}})
    if body.step == "completed":
        await record_job_pay(b, user)
    title, msg = STEP_MSG[body.step]
    await notify(b["user_id"], "booking_update", title, msg.format(name=user["name"].split(" ")[0], svc=b["service_name"]), f"/bookings/{bid}",
                 dedupe=f"progress:{bid}:{body.step}")
    return job_view(await db.bookings.find_one({"id": bid}, {"_id": 0}), user)


@partners_router.post("/partner/jobs/{bid}/photos")
async def job_photo(bid: str, kind: Literal["before", "after"] = "before", file: UploadFile = File(...), user: dict = Depends(partner_only)):
    b = await my_job(bid, user)
    if len(b.get("photos") or []) >= 12:
        raise HTTPException(400, "Up to 12 photos per job")
    r = await store_image(file, user, "photo")
    photo = {"kind": kind, "url": r["url"], "at": now_iso()}
    await db.bookings.update_one({"id": bid}, {"$push": {"photos": photo}})
    return photo
