"""Laundry core: config, prices, slots, the order state machine, the ledger and the (mock) payment gateway.

Money is integer paise, weight is integer grams, time is UTC in the database and Asia/Kolkata on screen.
Every number a rule needs comes from the config document, never from the code (DEFAULT_CONFIG only fills gaps).
"""
import copy
import math
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException

try:
    from backend.core import *  # noqa
    from backend import core as _core
except ModuleNotFoundError:
    from core import *  # noqa
    import core as _core


def _db():
    return _core.db


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat()


def parse(s: str) -> datetime:
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def ist(d: datetime) -> datetime:
    return d.astimezone(IST)


def at_ist(day, hhmm: str) -> datetime:
    """A wall-clock time in India on a given date, as an aware datetime."""
    h, m = hhmm.split(":")
    return datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=IST)


SERVICES = ("wash_fold", "wash_iron")
SPEEDS = ("next_day", "express")
SERVICE_LABEL = {"wash_fold": "Wash + Fold", "wash_iron": "Wash + Iron"}

DEFAULT_CONFIG = {
    "id": "global",
    "city": "Gurugram",
    # paise per kg of dry weight
    "prices": {
        "wash_fold": {"next_day": {"customer": 6900, "pro": 3500}, "express": {"customer": 9900, "pro": 4500}},
        "wash_iron": {"next_day": {"customer": 10900, "pro": 6500}, "express": {"customer": 14900, "pro": 7500}},
    },
    "min_grams": 4000, "round_grams": 500, "max_grams": 30000, "hold_multiplier": 1.3, "hold_round": 1000,
    "coupons": [{"code": "FIRSTWASH", "amount": 10000, "first_order_only": True, "active": True}],
    "referral_credit": 10000, "tip_options": [2000, 5000, 10000],
    "slots": {"next_day": [["07:00", "09:00"], ["09:00", "11:00"], ["17:00", "19:00"], ["19:00", "21:00"]], "express": [["07:00", "09:00"], ["09:00", "11:00"]]},
    "cutoff": {"next_day": "20:00", "express": "11:00"},          # next_day: last time to book a next-morning slot; express: last time to book same-day
    "min_lead_minutes": {"next_day": 60, "express": 30},
    "deliver_by": {"next_day": "20:00", "express": "21:00"},      # next_day: the day after pickup; express: the pickup day
    "offer_minutes": {"next_day": 15, "express": 5}, "alert_minutes": {"next_day": 45, "express": 15},
    "problem_window_hours": 48, "late_credit": 5000, "claim_order_cap": 200000, "claim_item_multiple": 10,
    "payout": {"min_withdraw": 20000, "withdraws_per_day": 2, "batch_time": "21:00"},
    "unlock": {"wash_iron_min_points": 200, "express_min_points": 600},
    "points": {"rating_5": 10, "rating_4": 3, "rating_3": -50, "rating_low": -100, "tip": 5, "on_time": 2, "late": -20, "dropped": -40, "claim_upheld": -150, "decay_pct": 10},
    "levels": [["New", 0], ["Trusted", 200], ["Star", 600]],
    "heavy_weight_alert_pct": 30, "masked_number": "99355 56714", "support_phone": "99355 56714",
    "messaging_hours": ["08:00", "21:00"], "default_capacity_grams": 30000,
}


async def get_config() -> dict:
    doc = await _db().ld_config.find_one({"id": "global"}, {"_id": 0}) or {}
    cfg = copy.deepcopy(DEFAULT_CONFIG)

    def merge(a, b):
        for k, v in b.items():
            if isinstance(v, dict) and isinstance(a.get(k), dict):
                merge(a[k], v)
            else:
                a[k] = v
    merge(cfg, doc)
    return cfg


# ---------------------------------------------------------------- weight and price
def billable_grams(grams: int, cfg: dict) -> int:
    """Dry weight rounded up to the next half kilo, never below the minimum charge."""
    step = cfg["round_grams"]
    return max(cfg["min_grams"], int(math.ceil(max(grams, 0) / step) * step))


def kg_price(cfg: dict, service: str, speed: str) -> dict:
    try:
        return cfg["prices"][service][speed]
    except KeyError:
        raise HTTPException(400, "That service is not available")


def amount_for(grams: int, rate: int) -> int:
    return int(round(grams * rate / 1000))


def ceil_to(v: float, step: int) -> int:
    return int(math.ceil(v / step) * step)


def quote(cfg: dict, service: str, speed: str, grams: int, *, first_order: bool = False, code: str = "", credits: int = 0) -> dict:
    if service not in SERVICES or speed not in SPEEDS:
        raise HTTPException(400, "Choose a service and a speed")
    if grams < 1 or grams > cfg["max_grams"]:
        raise HTTPException(400, f"Weight must be up to {cfg['max_grams'] // 1000} kg")
    pr = kg_price(cfg, service, speed)
    bg = billable_grams(grams, cfg)
    subtotal = amount_for(bg, pr["customer"])
    discount, applied = 0, ""
    code = (code or "").strip().upper()
    if code:
        c = next((c for c in cfg["coupons"] if c["code"].upper() == code and c.get("active", True)), None)
        if not c:
            raise HTTPException(400, "That code is not valid")
        if c.get("first_order_only") and not first_order:
            raise HTTPException(400, "That code is only for your first order")
        discount, applied = min(c["amount"], subtotal), c["code"].upper()
    after = subtotal - discount
    credits_used = max(0, min(credits, after))
    payable = after - credits_used
    return {"service": service, "speed": speed, "est_grams": grams, "billable_grams": bg, "rate": pr["customer"], "subtotal": subtotal, "discount": discount, "coupon": applied,
            "credits_used": credits_used, "payable": payable, "hold": ceil_to(payable * cfg["hold_multiplier"], cfg["hold_round"]) if payable else 0}


def pro_earning(cfg: dict, service: str, speed: str, grams: int) -> int:
    return amount_for(billable_grams(grams, cfg), kg_price(cfg, service, speed)["pro"])


# ---------------------------------------------------------------- slots
def slots_for(cfg: dict, speed: str, at: Optional[datetime] = None) -> list:
    """Pickup slots a customer can book right now, as dicts with a date, start, end and the deliver-by time."""
    at = ist(at or now())
    out = []
    lead = timedelta(minutes=cfg["min_lead_minutes"][speed])
    cutoff = cfg["cutoff"][speed]
    if speed == "express":
        if at >= at_ist(at.date(), cutoff):
            return []
        days = [at.date()]
    else:
        days = [at.date(), at.date() + timedelta(days=1)]
    for d in days:
        for s, e in cfg["slots"][speed]:
            start = at_ist(d, s)
            if start - at < lead:
                continue
            morning = int(s.split(":")[0]) < 12
            if speed == "next_day" and d > at.date() and morning and at >= at_ist(at.date(), cutoff):
                continue                                # after 8pm the next-morning slots are closed
            if speed == "next_day" and d > at.date() and not morning and at >= at_ist(at.date(), "23:00"):
                continue
            out.append({"date": d.isoformat(), "start": s, "end": e, "label": f"{'Today' if d == at.date() else 'Tomorrow'} {s}-{e}", "deliver_by": iso(deliver_by(cfg, speed, d))})
    return out


def deliver_by(cfg: dict, speed: str, pickup_day) -> datetime:
    day = pickup_day if speed == "express" else pickup_day + timedelta(days=1)
    return at_ist(day, cfg["deliver_by"][speed])


# ---------------------------------------------------------------- order state machine
STATUSES = ("booked", "assigned", "picked_up", "washing", "ready", "out_for_delivery", "delivered", "closed", "cancelled", "claim_open")
MOVES = {
    ("booked", "assigned"): {"pro", "admin", "system"},
    ("booked", "cancelled"): {"customer", "admin"},
    ("assigned", "cancelled"): {"customer", "admin"},
    ("assigned", "booked"): {"pro", "admin"},
    ("assigned", "picked_up"): {"pro", "admin"},
    ("picked_up", "washing"): {"pro", "admin"},
    ("washing", "ready"): {"pro", "admin"},
    ("ready", "out_for_delivery"): {"pro", "admin"},
    ("out_for_delivery", "delivered"): {"pro", "admin"},
    ("delivered", "claim_open"): {"customer", "admin"},
    ("claim_open", "closed"): {"admin"},
    ("delivered", "closed"): {"system", "customer", "admin"},
    ("picked_up", "cancelled"): {"admin"}, ("washing", "cancelled"): {"admin"}, ("ready", "cancelled"): {"admin"}, ("out_for_delivery", "cancelled"): {"admin"},
}
ACTIVE_STATUSES = ("booked", "assigned", "picked_up", "washing", "ready", "out_for_delivery")


def can_move(frm: str, to: str, actor_role: str) -> bool:
    return actor_role in MOVES.get((frm, to), set())


async def move(order: dict, to: str, actor: dict, note: str = "", sets: Optional[dict] = None) -> dict:
    """Change an order's status. Only the moves in MOVES are allowed, only for the right actor, and every move writes an order_events row."""
    role = actor.get("role", "system")
    if not can_move(order["status"], to, role):
        raise HTTPException(409, f"This order cannot go from {order['status'].replace('_', ' ')} to {to.replace('_', ' ')}")
    t = iso(now())
    res = await _db().ld_orders.update_one({"id": order["id"], "status": order["status"]}, {"$set": {**(sets or {}), "status": to, "updated_at": t}})
    if not res.matched_count:
        raise HTTPException(409, "This order just changed. Please refresh.")
    await _db().ld_order_events.insert_one({"id": uid(), "order_id": order["id"], "at": t, "from": order["status"], "to": to, "actor_role": role, "actor_id": actor.get("id", ""), "actor_name": actor.get("name", role.title()), "note": note})
    return await _db().ld_orders.find_one({"id": order["id"]}, {"_id": 0})


async def event(order_id: str, kind: str, actor: dict, note: str = "", data: Optional[dict] = None):
    await _db().ld_order_events.insert_one({"id": uid(), "order_id": order_id, "at": iso(now()), "from": "", "to": "", "kind": kind, "actor_role": actor.get("role", "system"), "actor_id": actor.get("id", ""), "actor_name": actor.get("name", "TezHelp"), "note": note, "data": data or {}})


# ---------------------------------------------------------------- ledger (double entry)
async def post(kind: str, ref: str, entries: list) -> str:
    """entries: (account, debit, credit) in paise. Debits must equal credits, or nothing is written."""
    entries = [(a, int(d), int(c)) for a, d, c in entries if d or c]
    if sum(e[1] for e in entries) != sum(e[2] for e in entries):
        raise ValueError(f"unbalanced ledger entry for {kind} {ref}")
    if not entries:
        return ""
    txn, t = uid(), iso(now())
    await _db().ld_ledger.insert_many([{"id": uid(), "txn": txn, "at": t, "kind": kind, "ref": ref, "account": a, "debit": d, "credit": c} for a, d, c in entries])
    return txn


async def balance(account: str) -> int:
    """credit minus debit. For pro and customer-credit accounts that is what is owed to them."""
    tot = 0
    async for e in _db().ld_ledger.find({"account": account}, {"_id": 0, "debit": 1, "credit": 1}):
        tot += e["credit"] - e["debit"]
    return tot


async def trial_balance() -> dict:
    d = c = 0
    async for e in _db().ld_ledger.find({}, {"_id": 0, "debit": 1, "credit": 1}):
        d += e["debit"]
        c += e["credit"]
    return {"debit": d, "credit": c, "balanced": d == c}


# ---------------------------------------------------------------- payments (mock adapter: swap for Razorpay by implementing the same four calls)
class MockGateway:
    async def _log(self, order_id: str, kind: str, amount: int) -> dict:
        ref = f"mock_{secrets.token_hex(5)}"
        await _db().ld_payments.insert_one({"id": uid(), "order_id": order_id, "kind": kind, "amount": amount, "ref": ref, "ok": True, "at": iso(now())})
        return {"ok": True, "ref": ref}

    async def hold(self, order_id: str, amount: int) -> dict:
        return await self._log(order_id, "hold", amount)

    async def capture(self, order_id: str, amount: int) -> dict:
        return await self._log(order_id, "capture", amount)

    async def release(self, order_id: str, amount: int) -> dict:
        return await self._log(order_id, "release", amount)

    async def refund(self, order_id: str, amount: int) -> dict:
        return await self._log(order_id, "refund", amount)

    async def payout(self, pro_id: str, amount: int) -> dict:
        return await self._log(pro_id, "payout", amount)


def gateway() -> MockGateway:
    return MockGateway()


async def next_order_no() -> str:
    n = (await _db().counters.find_one_and_update({"id": "ld_order"}, {"$inc": {"n": 1}}, upsert=True, return_document=True))["n"]
    return f"TZ-{100000 + n}"


def haversine_km(a: tuple, b: tuple) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def level_for(points: int, cfg: dict) -> str:
    name = cfg["levels"][0][0]
    for n, p in cfg["levels"]:
        if points >= p:
            name = n
    return name


def valid_pincode(p: str) -> str:
    p = (p or "").strip()
    if not (len(p) == 6 and p.isdigit() and p[0] != "0"):
        raise HTTPException(400, "Enter a valid 6-digit pincode")
    return p


def valid_point(lat, lng) -> tuple:
    """A precise map pin inside India. Both numbers are needed: the Pro uses them to find the door."""
    try:
        la, lo = float(lat), float(lng)
    except (TypeError, ValueError):
        raise HTTPException(400, "Pin your exact location on the map")
    if not (6.0 <= la <= 37.5 and 68.0 <= lo <= 98.0):
        raise HTTPException(400, "That map location is outside India. Move the pin to your address.")
    return round(la, 6), round(lo, 6)


def maps_url(lat, lng) -> str:
    return f"https://www.google.com/maps/dir/?api=1&destination={lat},{lng}" if lat is not None and lng is not None else ""


async def pros_in(pincode: str) -> int:
    """Approved Pros who work this pincode (online or not: she will be offered the job when she is online)."""
    return await _db().ld_pros.count_documents({"status": "active", "pincode": pincode})
