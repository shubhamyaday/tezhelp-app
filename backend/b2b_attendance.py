"""Shifts and attendance for office sites.

A shift is a staff member on a site on a working day. Shifts are created from the site's roster the first time anyone looks at that day.
A partner checks in with a selfie and their location, and checks out at the end. Location never blocks a check-in (a map pin can be a few
hundred metres off); it raises a flag the office can see. A shift counts as verified once it has a check-in with a photo, or an admin has
marked the person present by hand.
"""
import math
from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only
    from backend.uploads import store_image
    from backend.b2b import LIVE_STATUS
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only
    from uploads import store_image
    from b2b import LIVE_STATUS

attendance_router = APIRouter(prefix="/api")

EARLY_MIN = 60            # check-in opens this long before the shift
LATE_MIN = 15             # later than this after the start is "late"
EARLY_LEAVE_MIN = 30      # leaving more than this before the end is flagged
GEOFENCE_M = 250
MAX_PAST_DAYS = 62


def ist_now() -> datetime:
    return datetime.now(IST)


def _at(d: str, hhmm: str) -> datetime:
    y, m, dd = (int(x) for x in d.split("-"))
    h, mi = (int(x) for x in hhmm.split(":"))
    return datetime(y, m, dd, h, mi, tzinfo=IST)


def metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _day(value: Optional[str]) -> str:
    if not value:
        return today_ist().isoformat()
    try:
        d = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, "Date must look like 2026-12-31")
    if d > today_ist() + timedelta(days=14) or d < today_ist() - timedelta(days=MAX_PAST_DAYS):
        raise HTTPException(400, "Choose a date from the last two months up to two weeks ahead")
    return d.isoformat()


# ---------------------------------------------------------------- creating the day's shifts
async def ensure_day(d: str, partner_id: Optional[str] = None, client_id: Optional[str] = None) -> None:
    wd = date.fromisoformat(d).weekday()
    clients = {c["id"]: c async for c in db.b2b_clients.find({"status": {"$in": list(LIVE_STATUS)}, **({"id": client_id} if client_id else {})}, {"_id": 0, "id": 1, "name": 1})}
    if not clients:
        return
    q = {"status": "active", "client_id": {"$in": list(clients)}}
    if partner_id:
        q["staff.partner_id"] = partner_id
    leave: dict = {}
    async for s in db.b2b_sites.find(q, {"_id": 0}):
        sh = s.get("shift") or {}
        if wd not in sh.get("days", []):
            continue
        for st in s.get("staff", []):
            if partner_id and st["partner_id"] != partner_id:
                continue
            if (st.get("since") or "")[:10] > d:
                continue                                                   # joined after this day
            if st["partner_id"] not in leave:
                u = await db.users.find_one({"id": st["partner_id"]}, {"partner.leave_dates": 1}) or {}
                leave[st["partner_id"]] = set((u.get("partner") or {}).get("leave_dates") or [])
            doc = {"id": uid(), "site_id": s["id"], "client_id": s["client_id"], "partner_id": st["partner_id"], "date": d, "role": st["role"],
                   "start": sh["start"], "end": sh["end"], "status": "leave" if d in leave[st["partner_id"]] else "scheduled", "cover": False, "created_at": now_iso(), "history": []}
            await db.b2b_attendance.update_one({"site_id": s["id"], "partner_id": st["partner_id"], "date": d}, {"$setOnInsert": doc}, upsert=True)


# ---------------------------------------------------------------- how a shift looks right now
def state_of(r: dict, now: datetime) -> str:
    st = r["status"]
    if st in ("absent", "leave", "checked_out", "present"):
        return {"checked_out": "done", "present": "done"}.get(st, st)
    if st == "checked_in":
        return "no_checkout" if now > _at(r["date"], r["end"]) + timedelta(hours=2) else "in"
    start, end = _at(r["date"], r["start"]), _at(r["date"], r["end"])
    if now > end:
        return "no_show"
    if now >= start + timedelta(minutes=LATE_MIN):
        return "late_not_in"
    if now >= start - timedelta(minutes=EARLY_MIN):
        return "open"
    return "upcoming"


def flags_of(r: dict) -> list:
    f = []
    ci, co = r.get("check_in") or {}, r.get("check_out") or {}
    if r.get("late_minutes"):
        f.append(f"{r['late_minutes']} min late")
    if ci and ci.get("lat") is None:
        f.append("no location")
    if ci.get("away_m") is not None and ci["away_m"] > GEOFENCE_M:
        f.append(f"{int(ci['away_m'])} m from site")
    if co.get("early_min"):
        f.append(f"left {co['early_min']} min early")
    if ci.get("method") == "qr" and not ci.get("photo_url") and ci.get("lat") is None:
        f.append("QR scan only, no selfie or location")
    if r.get("manual"):
        f.append("marked by office")
    return f


async def _view(rows: list, now: datetime) -> list:
    sites = {s["id"]: s async for s in db.b2b_sites.find({"id": {"$in": list({r["site_id"] for r in rows})}}, {"_id": 0, "id": 1, "name": 1})}
    clients = {c["id"]: c["name"] async for c in db.b2b_clients.find({"id": {"$in": list({r["client_id"] for r in rows})}}, {"_id": 0, "id": 1, "name": 1})}
    users = {u["id"]: u async for u in db.users.find({"id": {"$in": list({r["partner_id"] for r in rows})}}, {"_id": 0, "id": 1, "name": 1, "mobile": 1})}
    out = []
    for r in rows:
        out.append({**{k: v for k, v in r.items() if k != "history"}, "state": state_of(r, now), "flags": flags_of(r), "site_name": (sites.get(r["site_id"]) or {}).get("name", ""),
                    "client_name": clients.get(r["client_id"], ""), "partner_name": (users.get(r["partner_id"]) or {}).get("name", "Removed"), "partner_mobile": (users.get(r["partner_id"]) or {}).get("mobile", "")})
    return out


# ---------------------------------------------------------------- partner
@attendance_router.get("/partner/attendance/today")
async def my_today(user: dict = Depends(partner_only)):
    d = today_ist().isoformat()
    await ensure_day(d, partner_id=user["id"])
    rows = await db.b2b_attendance.find({"partner_id": user["id"], "date": d}, {"_id": 0}).sort("start", 1).to_list(20)
    return await _view(rows, ist_now())


async def _mine(aid: str, user: dict) -> dict:
    r = await db.b2b_attendance.find_one({"id": aid, "partner_id": user["id"]})
    if not r:
        raise HTTPException(404, "Shift not found")
    return r


async def do_check_in(r: dict, user: dict, file: Optional[UploadFile], lat: Optional[float], lng: Optional[float], accuracy: Optional[float], method: str = "app") -> dict:
    """Shared by the app (selfie) and the site QR code (selfie optional). `r` is the partner's own shift row."""
    now = ist_now()
    if r["status"] != "scheduled":
        raise HTTPException(409, "You have already checked in for this shift" if r["status"] in ("checked_in", "checked_out") else "This shift is closed. Ask the office if this is a mistake.")
    start, end = _at(r["date"], r["start"]), _at(r["date"], r["end"])
    if now < start - timedelta(minutes=EARLY_MIN):
        raise HTTPException(400, f"Too early. Check-in opens at {(start - timedelta(minutes=EARLY_MIN)).strftime('%H:%M')}.")
    if now > end:
        raise HTTPException(400, "This shift has ended. Ask the office to mark you present.")
    if (lat is None) != (lng is None) or (lat is not None and not (-90 <= lat <= 90 and -180 <= lng <= 180)):
        raise HTTPException(400, "Location is not valid")
    site = await db.b2b_sites.find_one({"id": r["site_id"]}, {"_id": 0}) or {}
    away = metres(lat, lng, site["lat"], site["lng"]) if lat is not None and site.get("lat") is not None else None
    photo = await store_image(file, user, "photo") if file is not None and getattr(file, "filename", "") else None
    late = max(0, int((now - start).total_seconds() // 60))
    ci = {"at": now.isoformat(), "photo_url": photo["url"] if photo else "", "lat": lat, "lng": lng, "accuracy": accuracy, "away_m": None if away is None else round(away), "method": method}
    upd = {"status": "checked_in", "check_in": ci, "late_minutes": late if late > LATE_MIN else 0}
    event = "checked in" if method == "app" else "checked in by scanning the site QR code"
    res = await db.b2b_attendance.update_one({"id": r["id"], "status": "scheduled"}, {"$set": upd, "$push": {"history": {"at": now_iso(), "by": user["name"], "event": event}}})
    if not res.modified_count:
        raise HTTPException(409, "You have already checked in for this shift")
    return (await _view([await db.b2b_attendance.find_one({"id": r["id"]}, {"_id": 0})], now))[0]


async def do_check_out(r: dict, user: dict, file: Optional[UploadFile], lat: Optional[float], lng: Optional[float], method: str = "app") -> dict:
    now = ist_now()
    if r["status"] != "checked_in":
        raise HTTPException(409, "Check in first" if r["status"] == "scheduled" else "You have already checked out" if r["status"] == "checked_out" else "This shift is closed")
    cin = datetime.fromisoformat(r["check_in"]["at"])
    end = _at(r["date"], r["end"])
    photo = await store_image(file, user, "photo") if file is not None and getattr(file, "filename", "") else None
    early = max(0, int((end - now).total_seconds() // 60))
    co = {"at": now.isoformat(), "photo_url": photo["url"] if photo else "", "lat": lat, "lng": lng, "early_min": early if early > EARLY_LEAVE_MIN else 0, "method": method}
    event = "checked out" if method == "app" else "checked out by scanning the site QR code"
    await db.b2b_attendance.update_one({"id": r["id"], "status": "checked_in"}, {"$set": {"status": "checked_out", "check_out": co, "minutes_worked": max(0, int((now - cin).total_seconds() // 60))},
                                                                             "$push": {"history": {"at": now_iso(), "by": user["name"], "event": event}}})
    return (await _view([await db.b2b_attendance.find_one({"id": r["id"]}, {"_id": 0})], now))[0]


@attendance_router.post("/partner/attendance/{aid}/check-in")
async def check_in(aid: str, file: UploadFile = File(...), lat: Optional[float] = Form(None), lng: Optional[float] = Form(None),
                   accuracy: Optional[float] = Form(None), user: dict = Depends(partner_only)):
    return await do_check_in(await _mine(aid, user), user, file, lat, lng, accuracy)


@attendance_router.post("/partner/attendance/{aid}/check-out")
async def check_out(aid: str, file: Optional[UploadFile] = File(None), lat: Optional[float] = Form(None), lng: Optional[float] = Form(None), user: dict = Depends(partner_only)):
    return await do_check_out(await _mine(aid, user), user, file, lat, lng)


# ---------------------------------------------------------------- admin
@attendance_router.get("/admin/b2b/attendance")
async def board(date: Optional[str] = None, client_id: Optional[str] = None, admin: dict = Depends(admin_only)):
    d = _day(date)
    await ensure_day(d, client_id=client_id)
    q = {"date": d, **({"client_id": client_id} if client_id else {})}
    rows = await _view(await db.b2b_attendance.find(q, {"_id": 0}).sort([("start", 1), ("site_id", 1)]).to_list(1000), ist_now())
    c = {"expected": 0, "present": 0, "in": 0, "late": 0, "missing": 0, "absent": 0, "leave": 0}
    for r in rows:
        if r["state"] == "leave":
            c["leave"] += 1
            continue
        c["expected"] += 1
        if r["state"] in ("in", "done", "no_checkout"):
            c["present"] += 1
        if r["state"] == "in":
            c["in"] += 1
        if r.get("late_minutes"):
            c["late"] += 1
        if r["state"] in ("late_not_in", "no_show"):
            c["missing"] += 1
        if r["state"] == "absent":
            c["absent"] += 1
    return {"date": d, "counts": c, "rows": rows}


class MarkIn(BaseModel):
    status: Literal["present", "absent", "leave"]
    note: str = Field(default="", max_length=300)


@attendance_router.post("/admin/b2b/attendance/{aid}/mark")
async def mark(aid: str, body: MarkIn, admin: dict = Depends(admin_only)):
    r = await db.b2b_attendance.find_one({"id": aid})
    if not r:
        raise HTTPException(404, "Shift not found")
    if body.status in ("present", "absent") and not body.note.strip():
        raise HTTPException(400, "Add a short reason so the record is clear later")
    mins = int((_at(r["date"], r["end"]) - _at(r["date"], r["start"])).total_seconds() // 60)
    upd = {"status": body.status, "note": body.note.strip()}
    if body.status == "present":
        upd.update({"manual": True, "minutes_worked": mins})
    else:
        upd.update({"manual": False})
    await db.b2b_attendance.update_one({"id": aid}, {"$set": upd, "$push": {"history": {"at": now_iso(), "by": admin.get("name"), "event": f"marked {body.status}: {body.note.strip()}".strip(": ")}}})
    await audit(admin, "b2b_attendance_marked", "b2b_attendance", aid, {"status": body.status})
    if body.status == "absent":
        await notify(r["partner_id"], "account", "Marked absent", f"The office marked you absent on {r['date']}. {body.note.strip()}".strip(), "/partner", must_see=True)
    return (await _view([await db.b2b_attendance.find_one({"id": aid}, {"_id": 0})], ist_now()))[0]


class CoverIn(BaseModel):
    site_id: str
    date: str
    partner_id: str
    covering: str = Field(default="", max_length=60)      # who they are covering, for the record


@attendance_router.post("/admin/b2b/attendance/cover")
async def add_cover(body: CoverIn, admin: dict = Depends(admin_only)):
    d = _day(body.date)
    site = await db.b2b_sites.find_one({"id": body.site_id, "status": "active"}, {"_id": 0})
    if not site:
        raise HTTPException(404, "Site not found")
    p = await db.users.find_one({"id": body.partner_id, "role": "partner", "status": "active"}, {"_id": 0, "id": 1, "name": 1, "partner.type": 1, "partner.leave_dates": 1})
    if not p or (p.get("partner") or {}).get("type") == "vendor":
        raise HTTPException(400, "Choose an active staff member")
    if d in ((p.get("partner") or {}).get("leave_dates") or []):
        raise HTTPException(409, f"{p['name']} is on leave that day")
    if await db.b2b_attendance.find_one({"site_id": body.site_id, "partner_id": body.partner_id, "date": d}):
        raise HTTPException(409, f"{p['name']} is already rostered at this site that day")
    sh = site.get("shift") or {}
    doc = {"id": uid(), "site_id": site["id"], "client_id": site["client_id"], "partner_id": p["id"], "date": d, "role": "cover", "start": sh["start"], "end": sh["end"],
           "status": "scheduled", "cover": True, "covering": body.covering.strip(), "created_at": now_iso(), "history": [{"at": now_iso(), "by": admin.get("name"), "event": "added as cover"}]}
    await db.b2b_attendance.insert_one(doc)
    await audit(admin, "b2b_cover_added", "b2b_attendance", doc["id"], {"partner_id": p["id"]})
    await notify(p["id"], "account", "Cover shift", f"You are covering at {site['name']} on {d}, {sh['start']} to {sh['end']}. Open the app to see the address.", "/partner", must_see=True)
    return (await _view([{k: v for k, v in doc.items() if k != "_id"}], ist_now()))[0]


@attendance_router.get("/admin/b2b/attendance/month")
async def month_summary(month: Optional[str] = None, admin: dict = Depends(admin_only)):
    """Verified shifts per client for the month: the number an invoice is built from."""
    m = month or today_ist().strftime("%Y-%m")
    try:
        first = date.fromisoformat(m + "-01")
    except ValueError:
        raise HTTPException(400, "Month must look like 2026-12")
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    top = min(last, today_ist())
    if first > top:
        return {"month": m, "clients": []}
    if first < today_ist() - timedelta(days=MAX_PAST_DAYS + 31):
        raise HTTPException(400, "That month is too far back")
    d = first
    while d <= top:
        await ensure_day(d.isoformat())
        d += timedelta(days=1)
    now = ist_now()
    rows = await db.b2b_attendance.find({"date": {"$gte": first.isoformat(), "$lte": top.isoformat()}}, {"_id": 0}).to_list(50000)
    names = {c["id"]: c async for c in db.b2b_clients.find({}, {"_id": 0, "id": 1, "name": 1, "monthly_fee": 1})}
    out: dict = {}
    for r in rows:
        st = state_of(r, now)
        if st == "leave":
            continue
        o = out.setdefault(r["client_id"], {"client_id": r["client_id"], "client_name": (names.get(r["client_id"]) or {}).get("name", ""), "expected": 0, "verified": 0, "absent": 0, "no_show": 0, "late": 0, "flagged": 0, "cover_shifts": 0})
        if st in ("upcoming", "open"):
            continue
        o["expected"] += 1
        if st in ("in", "done", "no_checkout", "late_not_in") and r["status"] in ("checked_in", "checked_out", "present"):
            o["verified"] += 1
        if st == "absent":
            o["absent"] += 1
        if st in ("no_show", "late_not_in"):
            o["no_show"] += 1
        if r.get("late_minutes"):
            o["late"] += 1
        if len(flags_of(r)) > (1 if r.get("late_minutes") else 0):
            o["flagged"] += 1
        if r.get("cover"):
            o["cover_shifts"] += 1
    res = sorted(out.values(), key=lambda x: x["client_name"])
    for o in res:
        o["verified_pct"] = round(100 * o["verified"] / o["expected"]) if o["expected"] else 0
    return {"month": m, "clients": res}
