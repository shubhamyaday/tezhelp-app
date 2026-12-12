"""Shared core: db, security, pricing, availability, entitlements, notifications."""
import asyncio
import logging
import os
import re
import time
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone, date
from pathlib import Path
from zoneinfo import ZoneInfo

import bcrypt
import jwt
import razorpay
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo.errors import DuplicateKeyError

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

logger = logging.getLogger("tez")
IST = ZoneInfo("Asia/Kolkata")

client = AsyncIOMotorClient(os.environ["MONGO_URL"])
db = client[os.environ["DB_NAME"]]
JWT_SECRET = os.environ["JWT_SECRET"]
PENDING_HOLD_MINUTES = 15


def uid() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now().isoformat()


def today_ist() -> date:
    return datetime.now(IST).date()


def clean(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    doc.pop("_id", None)
    doc.pop("pin_hash", None)
    return doc


# ---------------------------------------------------------------- mobile / pin
def normalize_mobile(raw: str) -> str:
    s = re.sub(r"[\s\-()]", "", raw or "")
    if s.startswith("+"):
        if not re.fullmatch(r"\+\d{8,15}", s):
            raise HTTPException(400, "Enter a valid mobile number")
        return s
    if s.startswith("0"):
        s = s[1:]
    if s.startswith("91") and len(s) == 12:
        s = s[2:]
    if not re.fullmatch(r"[6-9]\d{9}", s):
        raise HTTPException(400, "Enter a valid 10-digit mobile number")
    return "+91" + s


def validate_pin(pin: str) -> None:
    if not re.fullmatch(r"\d{4}", pin or ""):
        raise HTTPException(400, "PIN must be exactly 4 digits")


def hash_pin(pin: str) -> str:
    return bcrypt.hashpw(pin.encode(), bcrypt.gensalt()).decode()


def check_pin(pin: str, pin_hash: str | None) -> bool:
    return bool(pin_hash) and bcrypt.checkpw(pin.encode(), pin_hash.encode())


# ---------------------------------------------------------------- tokens
def make_token(payload: dict, minutes: int) -> str:
    data = {**payload, "exp": now() + timedelta(minutes=minutes), "iat": now()}
    return jwt.encode(data, JWT_SECRET, algorithm="HS256")


def read_token(token: str, purpose: str) -> dict:
    try:
        data = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Session expired. Please sign in again.")
    if data.get("purpose") != purpose:
        raise HTTPException(401, "Invalid token")
    return data


async def current_user(request: Request) -> dict:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401, "Not signed in")
    data = read_token(auth[7:], "session")
    user = await db.users.find_one({"id": data["sub"]})
    if not user or user.get("status") != "active":
        raise HTTPException(401, "Account not active")
    if user.get("session_version", 0) != data.get("sv", 0):
        raise HTTPException(401, "Session expired. Please sign in again.")
    has_pin = bool(user.get("pin_hash"))
    return {**clean(user), "has_pin": has_pin}


async def optional_user(request: Request) -> dict | None:
    try:
        return await current_user(request)
    except HTTPException:
        return None


async def admin_user(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(403, "Admin access required")
    return user


# ---------------------------------------------------------------- rate limit
_hits: dict[str, list[float]] = defaultdict(list)


LEGAL_VERSION = "2026-12-12"      # bump when the Terms, Privacy Policy or Refund Policy change in a way people must agree to again


def need_agreement(accepted: bool) -> None:
    if not accepted:
        raise HTTPException(400, "Please agree to the Terms of Service, Privacy Policy and Refund Policy to continue")


def rate_limit(request: Request, bucket: str, limit: int, window: int = 300, per_ip: bool = True) -> None:
    # rightmost X-Forwarded-For entry is appended by our ingress; earlier entries are client-controlled
    ip = (request.headers.get("x-forwarded-for", "") or (request.client.host if request.client else "")).split(",")[-1].strip()
    key = f"{bucket}:{ip}" if per_ip else bucket
    t = time.time()
    _hits[key] = [h for h in _hits[key] if t - h < window]
    if len(_hits[key]) >= limit:
        raise HTTPException(429, "Too many attempts. Please wait a few minutes and try again.")
    _hits[key].append(t)


def pin_failures(request: Request, user_id: str, record: bool = False) -> int:
    """Wrong-PIN attempts for this account from this client in the last 15 min (per client, so others can't lock you out)."""
    ip = (request.headers.get("x-forwarded-for", "") or (request.client.host if request.client else "")).split(",")[-1].strip()
    key = f"pinfail:{user_id}:{ip}"
    t = time.time()
    _hits[key] = [h for h in _hits[key] if t - h < 900]
    if record:
        _hits[key].append(t)
    return len(_hits[key])


async def audit(actor: dict | None, action: str, entity: str, entity_id: str = "", details: dict | None = None):
    await db.audit_logs.insert_one({
        "id": uid(), "actor_id": (actor or {}).get("id", "system"), "actor_name": (actor or {}).get("name", "system"),
        "action": action, "entity": entity, "entity_id": entity_id, "details": details or {}, "created_at": now_iso(),
    })


# ---------------------------------------------------------------- settings
DEFAULT_SETTINGS = {
    "id": "global",
    "slot_times": ["08:00", "10:00", "12:00", "14:00", "16:00", "18:00"],
    "slot_capacity": 3,
    "full_time_bonus": 20,           # scoring: full-time partners are given work before part-timers, so salaried hours are used first
    "part_time_lead_hours": 24,      # part-timers are only given jobs starting at least this many hours ahead (they can be unreliable at short notice)
    "part_time_no_show_penalty": 30, # score lost per no-show for a part-timer (full-time partners lose the standard amount)
    "part_time_late_penalty": 10,
    "part_time_block_no_shows": 2,   # a part-timer with this many no-shows in the last 60 days gets no new jobs until cleared (0 = never block)
    "part_time_accept_mins": 30,     # a part-timer who has not accepted a job after this long loses it to the next best partner (0 = never)
    "member_reserved_partners": 1,   # members first: at every time slot this many free partners are held back from regular customers
    "member_reserve_pct": 15,        # and this share of a category's working time is never sold to regular customers
    "travel_buffer_mins": 30,       # gap kept after every job for travel and overruns; a partner can't be booked into it
    "sell_target_pct": 80,          # most of a category's working time that is sold in a day; the rest stays free for overruns, no-shows and same-day changes
    "booking_days_ahead": 14,
    "min_lead_hours": 3,
    "blocked_dates": [],
    "cancel_cutoff_hours": 4,
    "reschedule_cutoff_hours": 4,
    "whatsapp_number": "",
    "support_phone": "",
    "support_email": "support@tezhelp.com",
    "concierge_name": "Tez",
    "concierge_intro": "Hi, this is TezHelp support. Ask us anything about your laundry orders and we will reply on WhatsApp.",
    "concierge_hours": "9 AM – 8 PM, every day",
    "knowledge": [
        {"q": "How do membership visits work?", "a": "Your plan includes a set number of visits per billing period. Book them any time from the Membership tab; covered visits cost nothing extra."},
        {"q": "Can I reschedule or cancel?", "a": "Yes, from the booking details screen, up to the cut-off time shown there."},
    ],
    "terms_text": "By using TezHelp you agree to our terms of service. You pay by the kilo for the dry weight of your clothes, weighed by your Laundry Pro and shown with a photo. Next-day orders return by 8 pm the next day and express orders by 9 pm the same day. Report damage or loss within 48 hours, with photos, and claims are paid up to Rs 2,000 per order. The full terms are at app.tezhelp.com/terms.html.",
    "privacy_text": "TezHelp stores your name, mobile number, address and map location only to match your order to a Laundry Pro in your pincode and deliver it. Your Pro sees your full address only after she accepts your order. Laundry Pros' ID documents are kept private and seen only by authorised TezHelp staff. We never sell your data. To delete your account, contact support. The full policy is at app.tezhelp.com/privacy.html.",
    "refund_text": "Refunds go into your TezHelp wallet straight away. Cancel before pickup for a full refund. If your clothes weigh less than you booked, the difference comes back to your wallet after weighing. Late next-day orders get a Rs 50 credit and late express orders get the express extra back. Report a problem within 48 hours of delivery and we will wash again or pay for damage up to Rs 2,000. Unspent wallet money can be returned to your original payment method on request. The full policy is at app.tezhelp.com/refund.html.",
    "custom_membership": {},
    "platform_fee": 49,
    "business_name": "TezHelp Hospitality",
    "business_gstin": "09ASUPY0435F1Z7",
    "business_address": "5B/B-104 Vrindavan Colony, Telibagh, Lucknow, Uttar Pradesh 226002",
    "platform_fee_gst_rate": 18,
    "reminder_rules": [
        {"type": "visit_due", "enabled": True, "days_after_start": 7, "max_per_period": 2,
         "title": "Your monthly visit is waiting", "body": "Hi {name}, you have {remaining} visit(s) left on {plan}. Pick a slot that suits you.", "channels": ["in_app", "push"]},
        {"type": "upcoming_booking", "enabled": True, "hours_before": 24, "max_per_period": 1,
         "title": "Visit tomorrow", "body": "Hi {name}, your {service} visit is on {date} at {slot}.", "channels": ["in_app", "push"]},
        {"type": "renewal", "enabled": True, "days_before": 5, "max_per_period": 1,
         "title": "Membership renews soon", "body": "Hi {name}, your {plan} ends on {end_date}. Renew to keep your home cared for.", "channels": ["in_app", "push"]},
        {"type": "complimentary", "enabled": True, "days_after_start": 3, "max_per_period": 1,
         "title": "A complimentary service is included", "body": "Hi {name}, your {plan} includes {complimentary}. Ask Tez how to use it.", "channels": ["in_app"]},
    ],
}


async def get_settings() -> dict:
    s = await db.settings.find_one({"id": "global"}, {"_id": 0})
    if not s:
        await db.settings.insert_one(dict(DEFAULT_SETTINGS))
        s = dict(DEFAULT_SETTINGS)
    merged = {**DEFAULT_SETTINGS, **s}
    merged.pop("_id", None)
    # A saved copy of the old household-care wording must not hide the new laundry wording.
    for k in ("terms_text", "privacy_text", "refund_text"):
        if any(w in str(merged.get(k, "")) for w in ("household", "Memberships are billed")):
            merged[k] = DEFAULT_SETTINGS[k]
    return merged


# ---------------------------------------------------------------- payments
def razorpay_keys() -> tuple[str, str]:
    return os.environ.get("RAZORPAY_KEY_ID", ""), os.environ.get("RAZORPAY_KEY_SECRET", "")


def razorpay_client():
    kid, secret = razorpay_keys()
    if not kid or not secret:
        raise HTTPException(503, "Online payments are not configured yet. Please contact TezHelp support.")
    return razorpay.Client(auth=(kid, secret))


# ---------------------------------------------------------------- pricing
def r2(x: float) -> float:
    return round(float(x) + 1e-9, 2)


def line(name: str, unit_price: float, qty: int, gst_rate: float, kind: str, covered: bool = False, ref_id: str = "", list_price: float | None = None) -> dict:
    """One priced line. `list_price` is the normal price per unit when a lower one is charged (member price), so a discount can be shown."""
    base = 0.0 if covered else r2(unit_price * qty)
    gst = r2(base * gst_rate / 100)
    out = {"ref_id": ref_id, "kind": kind, "name": name, "qty": qty, "unit_price": r2(unit_price),
           "gst_rate": gst_rate, "amount": base, "gst": gst, "covered": covered}
    if list_price is not None:
        out["list_unit_price"] = r2(list_price)
    # display only (GST-inclusive); every calculation keeps using the ex-GST fields above
    out["unit_price_incl_gst"] = r2(unit_price * (1 + gst_rate / 100))
    out["amount_incl_gst"] = r2(base + gst)
    if list_price is not None:
        out["list_unit_price_incl_gst"] = r2(list_price * (1 + gst_rate / 100))
    return out


def totals(lines: list[dict]) -> dict:
    sub = r2(sum(l["amount"] for l in lines))
    gst = r2(sum(l["gst"] for l in lines))
    return {"lines": lines, "subtotal": sub, "gst": gst, "total": r2(sub + gst)}


# ---------------------------------------------------------------- bookings / availability
def active_booking_filter() -> dict:
    cutoff = (now() - timedelta(minutes=PENDING_HOLD_MINUTES)).isoformat()
    return {"$or": [{"status": {"$in": ["confirmed", "completed", "in_progress"]}},
                    {"status": "pending_payment", "created_at": {"$gte": cutoff}}]}


async def expire_stale_pending() -> None:
    cutoff = (now() - timedelta(minutes=PENDING_HOLD_MINUTES)).isoformat()
    await db.bookings.update_many({"status": "pending_payment", "created_at": {"$lt": cutoff}},
                                  {"$set": {"status": "expired", "payment_status": "expired", "assigned_to": "", "assigned_name": "", "reserved": False}})


def _mins(t: str) -> int:
    h, m = map(int, t.split(":"))
    return h * 60 + m


def partner_works(p: dict, ds: str, t: str, duration: int) -> bool:
    """Partner is online, not on leave, and the whole visit fits inside their working hours that weekday."""
    pp = p.get("partner") or {}
    if not pp.get("online", True) or ds in (pp.get("leave_dates") or []):
        return False
    wk = (pp.get("weekly") or {}).get(str(date.fromisoformat(ds).weekday())) or {}
    return bool(wk.get("on")) and _mins(wk.get("start", "09:00")) <= _mins(t) and _mins(t) + duration <= _mins(wk.get("end", "18:00"))


async def category_partners(category: str) -> list[dict]:
    return await db.users.find({"role": "partner", "status": "active", "partner.type": {"$nin": ["vendor", "crew"]}, "partner.categories": category}, {"_id": 0, "pin_hash": 0}).to_list(500)


def _overlaps(b: dict, t: str, duration: int, buf: int = 0) -> bool:
    """Two visits clash when they overlap, counting the travel buffer after each one."""
    s = _mins(b["slot"])
    return s < _mins(t) + duration + buf and _mins(t) < s + int(b.get("duration_mins") or 60) + buf


def _buffer(s: dict) -> int:
    try:
        return max(0, min(240, int(s.get("travel_buffer_mins") or 0)))
    except (TypeError, ValueError):
        return 0


def _target(s: dict) -> int:
    try:
        return max(10, min(100, int(s.get("sell_target_pct") if s.get("sell_target_pct") is not None else 100)))
    except (TypeError, ValueError):
        return 100


def _num(s: dict, k: str, default: float, lo: float, hi: float) -> float:
    try:
        return max(lo, min(hi, float(s.get(k) if s.get(k) is not None else default)))
    except (TypeError, ValueError):
        return default


def is_part_timer(p: dict) -> bool:
    return ((p.get("partner") or {}).get("engagement") or "full_time") == "part_time"


def is_member_booking(b: dict) -> bool:
    """A booking made by a member, free (covered by the plan) or paid: these come first for partners and capacity."""
    return bool(b.get("is_member") or b.get("covered") or b.get("membership_id"))


def part_timer_ok(p: dict, ds: str, t: str, s: dict, now_dt: datetime | None = None) -> bool:
    """Part-timers only get jobs starting far enough ahead; everyone else is always fine."""
    if not is_part_timer(p):
        return True
    hours = _num(s, "part_time_lead_hours", 24, 0, 240)
    try:
        start = slot_datetime(ds, t)
    except (ValueError, KeyError):
        return True
    return start >= (now_dt or datetime.now(IST)) + timedelta(hours=hours)


async def blocked_part_timers(pids: list, s: dict) -> set:
    """Part-timers with too many recent no-shows: no new jobs until the admin clears it (set the limit to 0 to switch this off)."""
    limit = int(_num(s, "part_time_block_no_shows", 2, 0, 20))
    if not limit or not pids:
        return set()
    rec = await track_record(pids)
    return {p for p, r in rec.items() if r["no_show"] >= limit}


def day_minutes(p: dict, ds: str) -> int:
    """Minutes this partner is working on that date (0 when off, on leave or offline)."""
    pp = p.get("partner") or {}
    if not pp.get("online", True) or ds in (pp.get("leave_dates") or []):
        return 0
    wk = (pp.get("weekly") or {}).get(str(date.fromisoformat(ds).weekday())) or {}
    return max(0, _mins(wk.get("end", "18:00")) - _mins(wk.get("start", "09:00"))) if wk.get("on") else 0


async def availability(service: dict, days: int | None = None, member: bool = False) -> list[dict]:
    s = await get_settings()
    days = days or int(s["booking_days_ahead"])
    lead = int(service.get("min_lead_hours") or s["min_lead_hours"])
    cap = int(service.get("slot_capacity") or s["slot_capacity"])
    duration = int(service.get("duration_mins") or 60)
    buf, target = _buffer(s), _target(s)
    reserve_pct = _num(s, "member_reserve_pct", 15, 0, 90)
    reg_target = max(10, min(target, int(100 - reserve_pct)))            # regular customers never get the share kept for members; members can use all of it
    keep = int(_num(s, "member_reserved_partners", 1, 0, 10))
    blocked = set(s.get("blocked_dates") or []) | set(service.get("blocked_dates") or [])
    allowed_days = service.get("available_weekdays") or [0, 1, 2, 3, 4, 5, 6]
    start = today_ist()
    end = start + timedelta(days=days)
    # Capacity comes from the partners who do this category; with no partners set up yet it falls back to the slot capacity setting.
    pool = await category_partners(service.get("category") or "")
    pool_ids = {p["id"] for p in pool}
    stopped = await blocked_part_timers([p["id"] for p in pool if is_part_timer(p)], s)
    same_cat = {x["id"] async for x in db.services.find({"category": service.get("category") or ""}, {"id": 1})}
    by_date: dict[str, list[dict]] = defaultdict(list)
    async for b in db.bookings.find({"date": {"$gte": start.isoformat(), "$lte": end.isoformat()}, **active_booking_filter()},
                                    {"_id": 0, "id": 1, "date": 1, "slot": 1, "duration_mins": 1, "service_id": 1, "assigned_to": 1}):
        by_date[b["date"]].append(b)
    earliest = datetime.now(IST) + timedelta(hours=lead)
    out = []
    for i in range(days + 1):
        d = start + timedelta(days=i)
        ds = d.isoformat()
        if ds in blocked or d.weekday() not in allowed_days:
            continue
        slots = []
        day_cap = sum(day_minutes(p, ds) for p in pool)                  # everything this category can do that day
        day_booked = sum(int(b.get("duration_mins") or 60) + buf for b in by_date[ds]
                         if b.get("assigned_to") in pool_ids or (not b.get("assigned_to") and b.get("service_id") in same_cat))
        # keep part of the day unsold: always allow at least one more visit so a small team is never closed outright
        sellable = max(day_cap * reg_target / 100, duration + buf) if pool else 0
        for t in s["slot_times"]:
            hh, mm = map(int, t.split(":"))
            dt = datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST)
            if dt < earliest:
                continue
            if pool:
                free = [p for p in pool if partner_works(p, ds, t, duration) and p["id"] not in stopped and part_timer_ok(p, ds, t, s)
                        and not any(b.get("assigned_to") == p["id"] and _overlaps(b, t, duration, buf) for b in by_date[ds])]
                # unassigned jobs of this category in the same window still need one of these partners
                waiting = sum(1 for b in by_date[ds] if b.get("service_id") in same_cat and b.get("assigned_to") not in pool_ids and _overlaps(b, t, duration, buf))
                left = len(free) - waiting
                if not member and len(pool) >= 2:
                    left -= keep                                          # members first: a partner stays free at every slot for a member
                if not member and reg_target < 100 and day_booked + duration + buf > sellable:
                    left = 0                                              # the day has reached what may be sold to regular customers (members are not held to it)
            else:
                left = cap - sum(1 for b in by_date[ds] if b["slot"] == t)
            if left > 0:
                slots.append({"time": t, "remaining": left})
        if slots:
            out.append({"date": ds, "slots": slots})
    return out


# How a partner is chosen among those free. Higher is better; ties go to the lighter day, then the name.
SCORE = {"base": 100, "per_job_today": 4, "same_area_adjacent": 15, "covers_area": 8, "no_show": 15, "late": 5, "decline": 3, "penalty_cap": 40,
         "rating_per_star": 8, "rating_min": -10, "rating_max": 8, "experience_max": 5}


def place_of(b: dict) -> tuple:
    """(pincode, locality) of a booking's home, lower-cased, for matching nearby jobs and the areas a partner covers."""
    h = (b or {}).get("household_snapshot") or {}
    return (str(h.get("pincode") or "").strip().lower(), str(h.get("locality") or "").strip().lower())


def _same_place(a: tuple, b: tuple) -> bool:
    return bool((a[0] and a[0] == b[0]) or (a[1] and a[1] == b[1]))


async def track_record(pids: list, days: int = 60) -> dict:
    """What each partner has done lately: completed jobs, no-shows, lateness, declines and the average review."""
    if not pids:
        return {}
    since = (today_ist() - timedelta(days=days)).isoformat()
    rec = {p: {"done": 0, "no_show": 0, "late": 0, "decline": 0, "ratings": []} for p in pids}
    ids = {}
    async for b in db.bookings.find({"date": {"$gte": since}, "$or": [{"assigned_to": {"$in": pids}}, {"declined_by": {"$in": pids}}]},
                                    {"_id": 0, "id": 1, "assigned_to": 1, "declined_by": 1, "status": 1, "palerts": 1}):
        r = rec.get(b.get("assigned_to"))
        if r:
            r["done"] += 1 if b.get("status") == "completed" else 0
            al = b.get("palerts") or {}
            r["no_show"] += 1 if "no_show_flag" in al else 0
            r["late"] += 1 if ("late_escalate" in al or "late_ping" in al) else 0
            ids[b["id"]] = b["assigned_to"]
        for p in b.get("declined_by") or []:
            if p in rec:
                rec[p]["decline"] += 1
    if ids:
        async for rv in db.reviews.find({"booking_id": {"$in": list(ids)}}, {"_id": 0, "booking_id": 1, "rating": 1}):
            if rv.get("rating"):
                rec[ids[rv["booking_id"]]]["ratings"].append(float(rv["rating"]))
    return rec


def score_partner(p: dict, day: list, t: str, duration: int, where: tuple, rec: dict, cfg: dict | None = None, member: bool = False) -> tuple:
    """Score one free partner for a job. Returns (score, reasons) where reasons are plain-language and shown to the team."""
    W, why = SCORE, []
    mine = [b for b in day if b.get("assigned_to") == p["id"]]
    s = float(W["base"]) - W["per_job_today"] * len(mine)
    if len(mine) == 0:
        why.append("no other jobs that day")
    elif len(mine) <= 1:
        why.append("a light day")
    ts, te = _mins(t), _mins(t) + duration
    near = [b for b in mine if _mins(b["slot"]) + int(b.get("duration_mins") or 60) <= ts or _mins(b["slot"]) >= te]
    before = max((b for b in near if _mins(b["slot"]) < ts), key=lambda b: _mins(b["slot"]), default=None)
    after = min((b for b in near if _mins(b["slot"]) >= te), key=lambda b: _mins(b["slot"]), default=None)
    if any(b and _same_place(place_of(b), where) for b in (before, after)):
        s += W["same_area_adjacent"]
        why.append("already working nearby that day")
    areas = (p.get("partner") or {}).get("areas") or []
    if any(a and a in where for a in areas):
        s += W["covers_area"]
        why.append("covers this area")
    cfg = cfg or {}
    part = is_part_timer(p)
    ns_w = _num(cfg, "part_time_no_show_penalty", W["no_show"], 0, 100) if part else W["no_show"]       # part-timers lose more for missing a job
    late_w = _num(cfg, "part_time_late_penalty", W["late"], 0, 100) if part else W["late"]
    pen = min(W["penalty_cap"] if not part else 100, rec["no_show"] * ns_w + rec["late"] * late_w + rec["decline"] * W["decline"])
    s -= pen
    if part:
        why.append("part-time")
        if member:
            s -= 50                                                  # members come first: a part-timer is used for them only if no one else can
    else:
        s += _num(cfg, "full_time_bonus", 0, 0, 100)
        if cfg.get("full_time_bonus"):
            why.append("full-time (salaried hours used first)")
    if pen == 0 and rec["done"] >= 3:
        why.append("clean record lately")
    elif pen:
        why.append("some missed or late jobs lately")
    if len(rec["ratings"]) >= 3:
        avg = sum(rec["ratings"]) / len(rec["ratings"])
        s += max(W["rating_min"], min(W["rating_max"], (avg - 4.0) * W["rating_per_star"]))
        if avg >= 4.5:
            why.append(f"rated {avg:.1f}")
    s += min(rec["done"], 50) / 50 * W["experience_max"]
    return round(s, 2), why


async def pick_partner(service: dict, ds: str, t: str, exclude_booking: str = "", skip: set | None = None, where: tuple | None = None,
                       member: bool = False, keep_free: int = 0) -> dict | None:
    """The best free partner for this category and window: no clash (with the travel gap), then scored on workload, being close to their other
    jobs that day, the areas they cover, their recent record and reviews. The result carries `_score` and `_why`."""
    duration = int(service.get("duration_mins") or 60)
    cfg = await get_settings()
    buf = _buffer(cfg)
    # unpaid holds count too: a partner reserved for a customer who is still paying is not free
    day = [b async for b in db.bookings.find({"date": ds, "id": {"$ne": exclude_booking}, **active_booking_filter()},
                                             {"_id": 0, "slot": 1, "duration_mins": 1, "assigned_to": 1, "household_snapshot.locality": 1, "household_snapshot.pincode": 1})]
    pool = await category_partners(service.get("category") or "")
    stopped = await blocked_part_timers([p["id"] for p in pool if is_part_timer(p)], cfg)
    free = [p for p in pool if partner_works(p, ds, t, duration) and p["id"] not in (skip or set()) and p["id"] not in stopped and part_timer_ok(p, ds, t, cfg)
            and not any(b.get("assigned_to") == p["id"] and _overlaps(b, t, duration, buf) for b in day)]
    if not free or (keep_free and len(pool) >= 2 and len(free) <= keep_free):      # regular customers never take the last partner held for members
        return None
    where = where or ("", "")
    rec = await track_record([p["id"] for p in free])
    ranked = []
    for p in free:
        sc, why = score_partner(p, day, t, duration, where, rec[p["id"]], cfg, member)
        ranked.append((-sc, sum(1 for b in day if b.get("assigned_to") == p["id"]), p["name"], p["id"], {**p, "_score": sc, "_why": why}))
    ranked.sort(key=lambda x: x[:4])
    return ranked[0][4]


async def partner_is_free(p: dict, ds: str, t: str, duration: int, exclude_booking: str = "") -> bool:
    """Final check for one partner, run while holding their lock: still working then, and nothing already booked in that window."""
    if not partner_works(p, ds, t, duration):
        return False
    buf = _buffer(await get_settings())
    async for b in db.bookings.find({"date": ds, "assigned_to": p["id"], "id": {"$ne": exclude_booking}, **active_booking_filter()}, {"_id": 0, "slot": 1, "duration_mins": 1}):
        if _overlaps(b, t, duration, buf):
            return False
    return True


@asynccontextmanager
async def partner_lock(pid: str, ds: str, wait: float = 2.0):
    """A short lock on one partner's day, so two customers can't be given the same partner at the same moment. Yields whether it was obtained.
    It lives in the database (a document with a unique id), so it holds across several server processes; one left behind by a crash expires after 30 seconds."""
    key, got, end = f"{pid}:{ds}", False, time.monotonic() + wait
    while True:
        await db.slot_locks.delete_many({"_id": key, "at": {"$lt": (now() - timedelta(seconds=30)).isoformat()}})
        try:
            await db.slot_locks.insert_one({"_id": key, "at": now_iso()})
            got = True
            break
        except DuplicateKeyError:
            if time.monotonic() >= end:
                break
            await asyncio.sleep(0.05)
    try:
        yield got
    finally:
        if got:
            await db.slot_locks.delete_one({"_id": key})


async def insert_reserved(b: dict, svc: dict) -> None:
    """Insert a new booking that already holds a specific partner, so a paid booking always has someone to do it. Raises 409 when no partner can
    be held for that time. Where the category has no partners set up yet there is nothing to hold and the booking is inserted as before."""
    if not await category_partners(svc.get("category") or ""):
        await db.bookings.insert_one(b)
        return
    skip: set = set()
    member = is_member_booking(b)
    keep = 0 if member else int(_num(await get_settings(), "member_reserved_partners", 1, 0, 10))
    while True:
        p = await pick_partner(svc, b["date"], b["slot"], "", skip, where=place_of(b), member=member, keep_free=keep)
        if not p:
            if member:                                   # a member is never turned away: keep the booking unassigned and let confirmation find or make room for a partner
                await db.bookings.insert_one(b)
                return
            raise HTTPException(409, "That slot was just taken. Please pick another time.")
        async with partner_lock(p["id"], b["date"]) as got:
            if got and await partner_is_free(p, b["date"], b["slot"], int(b.get("duration_mins") or 60)):
                b.update({"assigned_to": p["id"], "assigned_name": p["name"], "assigned_photo": (p.get("partner") or {}).get("photo_url", ""), "reserved": True})
                await db.bookings.insert_one(b)       # a duplicate-key error here is the caller's idempotency case; the lock is released either way
                return
        skip.add(p["id"])


async def slot_is_free(service: dict, ds: str, slot: str, exclude_booking: str | None = None, member: bool = False) -> bool:
    for d in await availability(service, member=member):
        if d["date"] == ds:
            return any(x["time"] == slot for x in d["slots"])
    return False


def slot_datetime(ds: str, slot: str) -> datetime:
    y, m, d = map(int, ds.split("-"))
    hh, mm = map(int, slot.split(":"))
    return datetime(y, m, d, hh, mm, tzinfo=IST)


# ---------------------------------------------------------------- memberships
async def refresh_membership_status(m: dict) -> dict:
    if m["status"] == "active" and m["end_date"] < today_ist().isoformat():
        m["status"] = "expired"
        await db.memberships.update_one({"id": m["id"]}, {"$set": {"status": "expired"}})
    return m


async def visits_used(m: dict) -> int:
    return await db.bookings.count_documents({"membership_id": m["id"], "covered": True, **active_booking_filter()})


async def active_membership(user_id: str) -> dict | None:
    m = await db.memberships.find_one({"user_id": user_id, "status": {"$in": ["active", "paused"]}}, {"_id": 0},
                                      sort=[("end_date", -1)])
    if not m:
        return None
    m = await refresh_membership_status(m)
    return m if m["status"] in ("active", "paused") else None


async def membership_view(m: dict) -> dict:
    used = await visits_used(m) + int(m.get("visits_used_offset", 0))
    total = int(m.get("visits_total", 0))
    plan = m.get("plan_snapshot", {})
    ents = m.get("entitlements") or [{"service_id": sid, "name": "", "units_per_visit": 1, "visits_total": total}
                                     for sid in plan.get("included_service_ids", [])[:1]]
    out_ents = []
    for i, e in enumerate(ents):
        u = await db.bookings.count_documents({"membership_id": m["id"], "covered": True, "service_id": e["service_id"], **active_booking_filter()})
        if i == 0:
            u += int(m.get("visits_used_offset", 0))
        out_ents.append({**e, "visits_used": u, "visits_remaining": max(0, int(e["visits_total"]) - u)})
    remaining = sum(e["visits_remaining"] for e in out_ents) if m.get("entitlements") else max(0, total - used)
    days_left = (date.fromisoformat(m["end_date"]) - today_ist()).days
    return {**m, "entitlements": out_ents, "visits_used": used, "visits_remaining": remaining, "days_left": days_left,
            "renewal_due": days_left <= 7, "plan_name": plan.get("name"),
            "next_eligible_visit": "Available now" if remaining > 0 and m["status"] == "active" else f"From {m['end_date']}"}


# Members pay for add-ons, on one-time bookings and on membership visits alike. Flip to True to bring plan credits back.
FREE_ADDON_CREDITS = False


async def addon_credits(m: dict | None, on_date: str | None = None) -> dict:
    """Free add-ons a plan gives per 30-day cycle (plan.free_addons_per_month, set by the admin). Used = free units on live bookings in that cycle."""
    none = {"per_month": 0, "used": 0, "remaining": 0, "cycle_start": None}
    if not FREE_ADDON_CREDITS:
        return none
    if not m or m.get("status") != "active" or not m.get("plan_id"):
        return none
    plan = await db.plans.find_one({"id": m["plan_id"]}, {"_id": 0, "free_addons_per_month": 1}) or {}
    per = int(plan.get("free_addons_per_month") or 0)
    if per <= 0:
        return none
    start = date.fromisoformat(m["start_date"][:10]) + timedelta(days=int(m.get("pause_shift_days") or 0))
    day = date.fromisoformat(on_date) if on_date else today_ist()
    idx = max(0, (day - start).days // 30)
    cycle_start = (start + timedelta(days=30 * idx)).isoformat()
    used = 0
    async for b in db.bookings.find({"credit_membership_id": m["id"], "credit_cycle_start": cycle_start, **active_booking_filter()}, {"free_addons": 1}):
        used += int(b.get("free_addons") or 0)
    return {"per_month": per, "used": used, "remaining": max(0, per - used), "cycle_start": cycle_start}


# ---------------------------------------------------------------- notifications
async def notify(user_id: str, ntype: str, title: str, body: str, link: str = "", push: bool = True, dedupe: str | None = None, must_see: bool = False):
    """`must_see`: something the customer has to act on (an approval). It is never dropped by their notification-category settings."""
    if dedupe and await db.notifications.find_one({"dedupe": dedupe}):
        return
    user = await db.users.find_one({"id": user_id}, {"notif_prefs": 1})
    prefs = (user or {}).get("notif_prefs") or {}
    category = {"booking_confirmed": "bookings", "booking_update": "bookings", "booking_reminder": "reminders",
                "membership": "membership", "payment": "payments", "tez_reminder": "reminders",
                "account": "account"}.get(ntype, "account")
    if prefs.get(category) is False and category not in ("account", "payments") and not must_see:
        return
    await db.notifications.insert_one({"id": uid(), "user_id": user_id, "type": ntype, "title": title, "body": body,
                                       "link": link, "read": False, "dedupe": dedupe, "created_at": now_iso()})
    if push:
        try:
            try:
                from web_push import send_web_push
            except ModuleNotFoundError:
                from backend.web_push import send_web_push
            await send_web_push(user_id, title, body, link or "/")
        except Exception as e:  # never block
            logger.warning(f"Web push failed (non-blocking): {e}")
    if push and prefs.get("push", True):
        try:
            from push import send_push
        except ModuleNotFoundError:
            from backend.push import send_push
        try:
            await send_push([user_id], {"title": title, "message": body, "action_url": link or "/"},
                            idempotency_key=dedupe)
        except Exception as e:  # never block
            logger.warning(f"Push failed (non-blocking): {e}")
