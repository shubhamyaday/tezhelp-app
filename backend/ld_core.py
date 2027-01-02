"""Laundry core: config, prices, slots, the order state machine, the ledger and the (mock) payment gateway.

Money is integer paise, weight is integer grams, time is UTC in the database and Asia/Kolkata on screen.
Every number a rule needs comes from the config document, never from the code (DEFAULT_CONFIG only fills gaps).
"""
import asyncio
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


SERVICES = ("wash_fold", "wash_iron", "iron_piece")    # what can be booked. "iron_only" (ironing by the kilo) was replaced by "iron_piece" on 28 Dec 2026: old orders keep it, new ones cannot use it
RETIRED_SERVICES = ("iron_only",)
IRONING = ("iron_piece", "iron_only")              # no washing or drying in these
PIECE_GRAMS = 250                                 # an ironing order is counted, not weighed: its `grams` are always pieces x this, so Pro capacity and the kilo reports stay true
AMB_SERVICES = ("wash_fold", "wash_iron")          # the ambassador program covers these two; ironing-only has no free kilos
SPEEDS = ("next_day", "express")
ALL_SPEEDS = ("next_day", "express", "tez")        # tez: ironing only, back within `tez_minutes` of the pickup
SERVICE_LABEL = {"wash_fold": "Wash + Fold", "wash_iron": "Wash + Iron", "iron_piece": "Iron only", "iron_only": "Iron only"}
SPEED_LABEL = {"next_day": "next-day", "express": "express", "tez": "Tez (120 min)"}


def speeds_of(service: str) -> tuple:
    return ALL_SPEEDS if service == "iron_piece" else SPEEDS


def per_piece(service: str) -> bool:
    return service == "iron_piece"


def pieces_of(grams: int) -> int:
    return int(math.ceil(max(0, grams) / PIECE_GRAMS))


def qty_text(service: str, grams: int) -> str:
    """How much is in an order, the way people say it: "20 pieces" for ironing, "5.5 kg" for the rest."""
    if per_piece(service):
        n = pieces_of(grams)
        return f"{n} piece{'' if n == 1 else 's'}"
    return f"{grams / 1000:g} kg"


WASH = ("wash_fold", "wash_iron")                  # washing services share one minimum load
SVC_RANK = {"wash_fold": 0, "wash_iron": 1, "iron_piece": 2, "iron_only": 3}


def order_lines(o: dict) -> list:
    """What an order holds, as [{service, grams}]: the weighed lines once it has been weighed, the booked lines before that,
    and for orders made before an order could hold several services, the one service it was booked with."""
    for src in (o.get("final"), o.get("quote")):
        if src and src.get("lines"):
            return [{"service": l["service"], "grams": int(l.get("grams", 0))} for l in src["lines"]]
    return [{"service": o.get("service", ""), "grams": int(o.get("final_grams") or o.get("est_grams") or 0)}]


def lines_text(lines: list) -> str:
    """"4 kg Wash + Fold, 20 pieces Iron only". A service that has not been weighed yet is named without a quantity."""
    return ", ".join((f"{qty_text(l['service'], l['grams'])} " if l.get("grams") else "") + SERVICE_LABEL.get(l["service"], l["service"]) for l in lines)


def qty_of(o: dict, grams: Optional[int] = None) -> str:
    """How much is in an order, for a message: one quantity for a one-service order, one per service for a mixed one."""
    lines = order_lines(o)
    if len(lines) > 1:
        return " + ".join(qty_text(l["service"], l["grams"]) if l["grams"] else SERVICE_LABEL.get(l["service"], l["service"]) for l in lines)
    return qty_text(o["service"], grams if grams is not None else (o.get("final_grams") or o.get("est_grams") or 0))


def ironing_only(o: dict) -> bool:
    """True when nothing in the order is washed: it is ironing by the piece (or the old ironing by the kilo) only."""
    return all(l["service"] in IRONING for l in order_lines(o))


def needs_iron_unlock(o: dict) -> bool:
    return any(l["service"] == "wash_iron" or l["service"] in IRONING for l in order_lines(o))


DEFAULT_CONFIG = {
    "id": "global",
    "city": "Gurugram",
    # GST is added on top of the price, on the amount after any coupon. TezHelp collects it for the government (ledger account gst_payable) and it is not TezHelp revenue.
    "gst": {"pct": 18, "service_pct": 18, "gstin": "", "sac": "999799", "service_sac": "999711"},
    # Trust & Safety Fee: a flat amount (paise) charged once on each order that is accepted and completed, to help cover identity checks, safety screening, fraud prevention and order protection.
    # It is paid at booking with the rest and handed back if the order is cancelled. It is TezHelp revenue (the Pro gets none of it) and GST applies to it. 0 means no fee.
    "trust_fee": {"amount": 0},
    # Ambassador program: selected customers get free kilos every calendar month on next-day orders, then a lower per-kilo price. Off until the admin switches it on.
    # `free_grams` and `rate` (paise a kilo) are per service. `valid_days` is how long a new ambassador stays one. The free kilos are TezHelp's cost, booked like a coupon.
    "ambassador": {"enabled": False, "valid_days": 90, "free_grams": {"wash_fold": 20000, "wash_iron": 10000}, "rate": {"wash_fold": 5200, "wash_iron": 5200}},
    # Pilot: orders taken over WhatsApp or from a public link, paid by a UPI QR that the admin marks as paid. `whatsapp` is the business number with country code.
    "pilot": {"mode": "login", "whatsapp": "", "upi_id": "", "payee": "TezHelp", "site_url": "https://app.tezhelp.com", "api_url": "https://api.tezhelp.com",
              "greeting": "Hi TezHelp! I would like to book a laundry pickup.\n\nName:\nAddress (house no, area, pincode):\nService (Wash + Fold or Wash + Iron):\nApprox. weight in kg:\nPickup date and time:\n\nOr book in a minute without logging in: {order_link}"},
    # Minimum order weight (grams) for each service and speed. Orders below it are not accepted. Pickup and delivery are free on every order. A lighter load found at pickup is billed at this weight.
    "min_order_grams": {"wash_fold": {"next_day": 5000, "express": 5000}, "wash_iron": {"next_day": 5000, "express": 5000}, "iron_only": {"next_day": 5000, "express": 5000},
                        "iron_piece": {"next_day": 15 * PIECE_GRAMS, "express": 15 * PIECE_GRAMS, "tez": 5 * PIECE_GRAMS}},
    "max_pieces": {"next_day": 60, "express": 60, "tez": 15},          # the most clothes in one ironing order
    # paise per kg of the weight taken at pickup
    "prices": {
        # TezHelp keeps commission_pct of what the customer pays; the Pro rate is worked out from it (see get_config)
        "wash_fold": {"next_day": {"customer": 6900, "commission_pct": 49}, "express": {"customer": 9900, "commission_pct": 55}},
        "wash_iron": {"next_day": {"customer": 10900, "commission_pct": 40}, "express": {"customer": 14900, "commission_pct": 50}},
        "iron_only": {"next_day": {"customer": 4900, "commission_pct": 40}, "express": {"customer": 8900, "commission_pct": 50}},
        # ironing is paise per piece, not per kg
        "iron_piece": {"next_day": {"customer": 1200, "commission_pct": 25}, "express": {"customer": 1500, "commission_pct": 25}, "tez": {"customer": 3000, "commission_pct": 25}},
    },
    "booking_deposit": 4900,                                      # paise charged at booking when the customer picks services and the Pro weighs at the door; it is part of the final bill
    "min_grams": 1000, "round_grams": 500, "max_grams": 30000, "hold_multiplier": 1.3, "hold_round": 1000,
    "coupons": [{"code": "FIRSTWASH", "type": "flat", "amount": 10000, "first_order_only": True, "active": True, "per_user_limit": 1, "public": True}],
    "referral_credit": 10000, "tip_options": [2000, 5000, 10000],
    "slots": {"next_day": [["07:00", "09:00"], ["09:00", "11:00"], ["17:00", "19:00"], ["19:00", "21:00"]], "express": [["07:00", "09:00"], ["09:00", "11:00"]],
              "tez": [[f"{h}:00", f"{h + 1}:00"] for h in range(10, 21)]},
    "cutoff": {"next_day": "23:55", "express": "11:00", "tez": "20:30"},          # next_day: last time today to book for tomorrow (any slot, morning included); express: last time to book same-day
    "slots_off": {"next_day": [], "express": [], "tez": []},                 # pickup slots (by start time) the admin has switched off; customers see them greyed out
    "advance_days": 15,                                          # how many days ahead a customer can book a pickup (today + this many)
    "dispatch_lead_hours": 24,                                   # an order booked further ahead than this is held, then offered to Pros this long before pickup
    # Cancelling: `until` is the last stage a customer can cancel in on their own ("booked" = before a Pro is assigned, "assigned" = until pickup). A cancellation closer to pickup than
    # `free_hours` costs `fee` (paise, 0 = never), taken from what is refunded. Everything else goes back to the wallet. After pickup the customer must contact support.
    "cancel": {"until": "assigned", "free_hours": 0, "fee": 0},
    # Rescheduling: the customer moves the pickup to another open slot, up to `max_times`, and no later than `min_hours` before the current pickup. An assigned Pro is released and the order is offered again.
    "reschedule": {"enabled": True, "max_times": 2, "min_hours": 2},
    "min_lead_minutes": {"next_day": 60, "express": 30, "tez": 30},
    "tez_minutes": 120,                                           # Tez: back this long after the clothes are collected
    "deliver_by": {"next_day": "20:00", "express": "21:00"},      # next_day: the day after pickup; express: the pickup day
    "offer_minutes": {"next_day": 15, "express": 5, "tez": 5}, "alert_minutes": {"next_day": 45, "express": 15, "tez": 10},
    "problem_window_hours": 48, "late_credit": 5000, "claim_order_cap": 200000, "claim_item_multiple": 10,
    "payout": {"min_withdraw": 20000, "withdraws_per_day": 2, "batch_time": "21:00"},
    "unlock": {"wash_iron_min_points": 200, "express_min_points": 600},
    "points": {"rating_5": 10, "rating_4": 3, "rating_3": -50, "rating_low": -100, "tip": 5, "on_time": 2, "late": -20, "dropped": -40, "claim_upheld": -150, "decay_pct": 10},
    "levels": [["New", 0], ["Trusted", 200], ["Star", 600]],
    "apps": {"android_url": "", "ios_url": ""},                       # the store links for the customer app; empty shows "Coming soon"
    "reviews": {"google_url": "", "instagram_url": "", "facebook_url": "", "youtube_url": ""},     # shown in the WhatsApp message the admin sends after a delivery
    "heavy_weight_alert_pct": 30, "masked_number": "99355 56714", "support_phone": "99355 56714",
    "messaging_hours": ["08:00", "21:00"], "default_capacity_grams": 30000,
}


def pro_part(amount: int, commission_pct: float) -> int:
    """The Pro's share of an amount in paise: exactly (100 - TezHelp's %) of it, to the nearest paisa. With 25% commission the Pro gets 75.00% of the price, never 75.4%.
    Money is always worked out on the whole order, not on a rounded per-kg rate."""
    return int(math.floor(amount * (100 - float(commission_pct)) / 100 + 0.5))


def pro_rate(customer: int, pct: float) -> int:
    """What a Pro earns per kg, in paise (Rs 69 a kg at 75% is Rs 51.75). For showing the rate; what a Pro is paid is `pro_part` of the order."""
    return pro_part(customer, pct)


def _commission_from_rate(customer: int, pro: int) -> float:
    return round((customer - pro) * 100 / customer, 1) if customer else 0.0


async def get_config() -> dict:
    doc = await _db().ld_config.find_one({"id": "global"}, {"_id": 0}) or {}
    # prices saved before commission % existed carry a fixed Pro rate: turn it into a % so it still means the same
    for sv in (doc.get("prices") or {}).values():
        for e in (sv or {}).values():
            if isinstance(e, dict) and "commission_pct" not in e and e.get("customer") and e.get("pro"):
                e["commission_pct"] = _commission_from_rate(int(e["customer"]), int(e["pro"]))
                e.pop("pro", None)
    cfg = copy.deepcopy(DEFAULT_CONFIG)

    def merge(a, b):
        for k, v in b.items():
            if isinstance(v, dict) and isinstance(a.get(k), dict):
                merge(a[k], v)
            else:
                a[k] = v
    merge(cfg, doc)
    for sv in cfg["prices"].values():
        for e in sv.values():
            e["pro"] = pro_rate(int(e["customer"]), float(e["commission_pct"]))
            e["tezhelp"] = int(e["customer"]) - e["pro"]
    return cfg


# ---------------------------------------------------------------- weight and price
def min_order_grams(cfg: dict, service: str = "", speed: str = "") -> int:
    """The least weight an order of this service and speed can be (and is billed at)."""
    v = ((cfg.get("min_order_grams") or {}).get(service) or {}).get(speed)
    floor = PIECE_GRAMS if per_piece(service) else int(cfg["min_grams"])
    return max(floor, int(v)) if v else floor


def billable_grams(grams: int, cfg: dict, service: str = "", speed: str = "") -> int:
    """Weight at pickup rounded up to the next half kilo, never below the minimum charge for this service and speed. Ironing is counted, so it only rounds to whole pieces."""
    step = PIECE_GRAMS if per_piece(service) else cfg["round_grams"]
    return max(min_order_grams(cfg, service, speed), int(math.ceil(max(grams, 0) / step) * step))


def kg_price(cfg: dict, service: str, speed: str) -> dict:
    try:
        e = cfg["prices"][service][speed]
        if "pro" not in e:          # a config used straight from the defaults, without get_config()
            e = {**e, "pro": pro_rate(int(e["customer"]), float(e["commission_pct"]))}
        return e
    except KeyError:
        raise HTTPException(400, "That service is not available")


def gst_of(taxable: int, pct: float) -> int:
    """GST in paise on a taxable amount in paise, rounded to the nearest paisa."""
    return int(taxable * float(pct) / 100 + 0.5)


def amount_for(grams: int, rate: int) -> int:
    return int(round(grams * rate / 1000))


def price_of(service: str, grams: int, rate: int) -> int:
    """The price of an order in paise. `rate` is per piece for ironing and per kg for everything else."""
    return pieces_of(grams) * int(rate) if per_piece(service) else amount_for(grams, rate)


def ceil_to(v: float, step: int) -> int:
    return int(math.ceil(v / step) * step)


def coupon_by_code(cfg: dict, code: str) -> Optional[dict]:
    code = (code or "").strip().upper()
    return next((c for c in cfg["coupons"] if c["code"].upper() == code), None) if code else None


def coupon_discount(c: dict, subtotal: int) -> int:
    """How much a coupon takes off a given bill, before the budget cap."""
    if c.get("type") == "percent":
        d = int(subtotal * float(c.get("percent", 0)) / 100)
        if c.get("max_discount"):
            d = min(d, int(c["max_discount"]))
    else:
        d = int(c.get("amount", 0))
    return max(0, min(d, subtotal))


def coupon_state(c: dict, stats: dict, at: Optional[datetime] = None) -> str:
    """active | paused | scheduled | expired | used_up | budget_used. The reason a code cannot be used right now."""
    at = ist(at or now())
    if not c.get("active", True):
        return "paused"
    if c.get("starts_at") and at.date() < datetime.fromisoformat(c["starts_at"]).date():
        return "scheduled"
    if c.get("expires_at") and at.date() > datetime.fromisoformat(c["expires_at"]).date():
        return "expired"
    if c.get("usage_limit") and stats.get("uses", 0) >= int(c["usage_limit"]):
        return "used_up"
    if c.get("budget") and stats.get("spent", 0) >= int(c["budget"]):
        return "budget_used"
    return "active"


COUPON_WHY = {"paused": "That code is not valid", "scheduled": "That code is not live yet", "expired": "That code has expired",
              "used_up": "That code has been fully used", "budget_used": "That code has been fully used"}


def check_coupon(c: dict, subtotal: int, service: str, first_order: bool, stats: dict, at: Optional[datetime] = None) -> int:
    """The discount this code gives on this bill, or an error saying why not. `stats` = {uses, user_uses, spent}."""
    st = coupon_state(c, stats, at)
    if st != "active":
        raise HTTPException(400, COUPON_WHY[st])
    if c.get("first_order_only") and not first_order:
        raise HTTPException(400, "That code is only for your first order")
    if c.get("services") and service not in c["services"] and not (service == "iron_piece" and "iron_only" in c["services"]):   # a code saved for ironing by the kilo works for ironing by the piece
        raise HTTPException(400, "That code does not work for this service")
    if c.get("min_order") and subtotal < int(c["min_order"]):
        raise HTTPException(400, f"That code needs an order of at least Rs {int(c['min_order']) // 100}")
    if stats.get("user_uses", 0) >= int(c.get("per_user_limit") or 1):
        raise HTTPException(400, "You have already used that code")
    d = coupon_discount(c, subtotal)
    if c.get("budget"):
        d = min(d, max(0, int(c["budget"]) - stats.get("spent", 0)))
    return d


async def coupon_stats(code: str, user_id: Optional[str] = None) -> dict:
    """How much a code has been used: redemptions, this customer's redemptions and the money given away. Cancelled orders do not count."""
    uses, spent, mine = 0, 0, 0
    async for u in _db().ld_coupon_uses.find({"code": code.upper(), "status": "used"}, {"_id": 0, "discount": 1, "customer_id": 1}):
        uses += 1
        spent += int(u.get("discount", 0))
        mine += 1 if user_id and u.get("customer_id") == user_id else 0
    return {"uses": uses, "user_uses": mine, "spent": spent}


def quote(cfg: dict, service: str, speed: str, grams: int, *, first_order: bool = False, code: str = "", cstats: Optional[dict] = None, at: Optional[datetime] = None, enforce_min: bool = True, amb: Optional[dict] = None) -> dict:
    if service in RETIRED_SERVICES and not enforce_min:          # an order booked by the kilo before the change is still billed the way it was booked
        pass
    elif service not in SERVICES or speed not in speeds_of(service):
        raise HTTPException(400, "Tez is only for ironing. Choose next-day or express" if speed == "tez" and service in SERVICES else "Choose a service and a speed")
    if grams < 1 or grams > cfg["max_grams"]:
        raise HTTPException(400, f"Weight must be up to {cfg['max_grams'] // 1000} kg")
    mn = min_order_grams(cfg, service, speed)
    if enforce_min and grams < mn:
        raise HTTPException(400, f"The minimum order for {SERVICE_LABEL[service]}, {SPEED_LABEL[speed]} is {qty_text(service, mn)}")
    if enforce_min and per_piece(service) and pieces_of(grams) > int(cfg["max_pieces"][speed]):
        raise HTTPException(400, f"The most for {SERVICE_LABEL[service]}, {SPEED_LABEL[speed]} is {cfg['max_pieces'][speed]} pieces in one order")
    pr = kg_price(cfg, service, speed)
    bg = billable_grams(grams, cfg, service, speed)
    subtotal = price_of(service, bg, pr["customer"])
    discount, applied = 0, ""
    code = (code or "").strip().upper()
    ambassador = None
    if amb and speed == "next_day":                              # the ambassador benefit: free kilos first, then the ambassador rate
        free_g = max(0, min(bg, int((amb.get("free_left") or {}).get(service, 0))))
        rate = min(int(pr["customer"]), int((amb.get("rate") or {}).get(service, pr["customer"])))
        discount = subtotal - price_of(service, bg - free_g, rate)
        ambassador = {"free_grams": free_g, "paid_grams": bg - free_g, "rate": rate, "discount": discount, "free_left": max(0, int((amb.get("free_left") or {}).get(service, 0)) - free_g)}
        if code:
            raise HTTPException(400, "Your ambassador benefit cannot be combined with a coupon. Remove the code to use the benefit.")
    elif code:
        c = coupon_by_code(cfg, code)
        if not c:
            raise HTTPException(400, "That code is not valid")
        discount, applied = check_coupon(c, subtotal, service, first_order, cstats or {}, at), c["code"].upper()
    trust = max(0, int((cfg.get("trust_fee") or {}).get("amount", 0)))
    fee = trust
    g = cfg.get("gst") or {}
    gst_pct, svc_pct = float(g.get("pct", 0)), float(g.get("service_pct", 0))
    taxable = subtotal - discount + fee
    pro_share = pro_part(subtotal, pr["commission_pct"])        # exactly the declared share of the price, before any coupon (a coupon is TezHelp's cost)
    gp = gst_parts(subtotal, discount, pro_share, fee, gst_pct, svc_pct)
    gst = gp["gst"]
    return {"service": service, "speed": speed, "est_grams": grams, "billable_grams": bg, "pieces": pieces_of(bg) if per_piece(service) else 0, "rate": pr["customer"], "subtotal": subtotal, "discount": discount, "coupon": applied,
            "ambassador": ambassador, "fee": fee, "taxable": taxable, "gst_pct": gst_pct, "gst_service_pct": svc_pct, "pro_share": pro_share, "commission_pct": float(pr["commission_pct"]), "gst_service": gp["gst_service"], "gst_platform": gp["gst_platform"], "gst": gst, "payable": taxable + gst}


def _line_row(cfg: dict, service: str, speed: str, grams: int, bg: int) -> dict:
    pr = kg_price(cfg, service, speed)
    sub = price_of(service, bg, pr["customer"]) if grams > 0 or bg > 0 else 0
    return {"service": service, "grams": grams, "billable_grams": bg, "pieces": pieces_of(bg) if per_piece(service) and bg else 0, "rate": int(pr["customer"]), "subtotal": sub,
            "pro_share": pro_part(sub, pr["commission_pct"]), "commission_pct": float(pr["commission_pct"])}


def estimate_lines(cfg: dict, services: list, speed: str) -> list:
    """What is charged at booking when nothing has been weighed: the minimum load. Washing services share one minimum (the largest of theirs),
    billed at the cheapest of the washing services picked; the others are weighed at pickup. Ironing by the piece has its own minimum number of pieces."""
    services = sorted(set(services), key=lambda x: SVC_RANK.get(x, 9))
    wash = [x for x in services if x in WASH]
    cheapest = min(wash, key=lambda x: int(kg_price(cfg, x, speed)["customer"])) if wash else ""
    mn = max((min_order_grams(cfg, x, speed) for x in wash), default=0)
    out = []
    for x in services:
        if x in WASH:
            out.append({"service": x, "grams": mn if x == cheapest else 0})
        else:
            out.append({"service": x, "grams": min_order_grams(cfg, x, speed)})
    return out


def coupon_base(c: Optional[dict], lines: list) -> int:
    """The part of an order a coupon applies to: every line when the code covers all services, else only the lines of the services it names."""
    if not c:
        return 0
    allowed = c.get("services")
    return sum(int(l["subtotal"]) for l in lines if not allowed or l["service"] in allowed or (l["service"] == "iron_piece" and "iron_only" in allowed))


def quote_lines(cfg: dict, items: list, speed: str, *, estimate: bool = False, first_order: bool = False, code: str = "", cstats: Optional[dict] = None, at: Optional[datetime] = None,
                enforce_min: bool = True, amb: Optional[dict] = None) -> dict:
    """Price an order of one or more services. `items` is [{service, grams}] (or bare service names when `estimate` is true).
    estimate=True prices the minimum load for the services picked, which is what a customer pays at booking; the real weights come at pickup.
    One service gives exactly what `quote` gives (plus a `lines` list). Several services are priced line by line and added up:
    each at its own rate and Pro share, the washing ones sharing one minimum, one Trust & Safety Fee, a coupon on the lines it covers, GST on the total."""
    raw = [{"service": i} if isinstance(i, str) else dict(i) for i in items]
    seen = set()
    for i in raw:
        if i["service"] in seen:
            raise HTTPException(400, "Each service can only be picked once")
        seen.add(i["service"])
    if not raw:
        raise HTTPException(400, "Choose at least one service")
    for i in raw:
        if i["service"] in RETIRED_SERVICES and not enforce_min:
            continue
        if i["service"] not in SERVICES or speed not in speeds_of(i["service"]):
            raise HTTPException(400, "Tez is only for ironing. Choose next-day or express" if speed == "tez" and i["service"] in SERVICES else "Choose a service and a speed")
    if len(raw) > 1 and speed == "tez":
        raise HTTPException(400, "Tez is only for ironing. Choose next-day or express")
    lines = estimate_lines(cfg, [i["service"] for i in raw], speed) if estimate else sorted(({"service": i["service"], "grams": int(i.get("grams", 0))} for i in raw), key=lambda x: SVC_RANK.get(x["service"], 9))
    lines = [l for l in lines if estimate or l["grams"] > 0]                       # a service with nothing in it is not part of the order
    if not lines:
        raise HTTPException(400, "Choose at least one service")
    if len(lines) == 1 and lines[0]["grams"] > 0:
        l = lines[0]
        q = quote(cfg, l["service"], speed, l["grams"], first_order=first_order, code=code, cstats=cstats, at=at, enforce_min=enforce_min and not estimate, amb=amb)
        q["lines"] = [{"service": l["service"], "grams": l["grams"], "billable_grams": q["billable_grams"], "pieces": q["pieces"], "rate": q["rate"], "subtotal": q["subtotal"], "pro_share": q["pro_share"], "commission_pct": q["commission_pct"]}]
        q["weigh_at_door"] = estimate
        return q
    # several services: each line on its own, then the washing minimum shared between the washing lines
    rows = []
    for l in lines:
        g = int(l["grams"])
        if g > cfg["max_grams"] * (2 if not enforce_min else 1):
            raise HTTPException(400, f"Weight must be up to {cfg['max_grams'] // 1000} kg")
        if per_piece(l["service"]):
            bg = billable_grams(g, cfg, l["service"], speed) if g else 0
            if enforce_min and g and pieces_of(bg) > int(cfg["max_pieces"][speed]):
                raise HTTPException(400, f"The most for {SERVICE_LABEL[l['service']]}, {SPEED_LABEL[speed]} is {cfg['max_pieces'][speed]} pieces in one order")
        else:
            bg = int(math.ceil(g / cfg["round_grams"]) * cfg["round_grams"]) if g else 0
        rows.append({"service": l["service"], "grams": g, "bg": bg})
    wash_rows = [r for r in rows if r["service"] in WASH and r["grams"] > 0]
    if wash_rows:
        mn = max(min_order_grams(cfg, r["service"], speed) for r in wash_rows)
        short = max(0, mn - sum(r["bg"] for r in wash_rows))
        if short:                                                   # a light load is billed up to the minimum, at the cheapest washing rate in it
            min(wash_rows, key=lambda r: int(kg_price(cfg, r["service"], speed)["customer"]))["bg"] += short
    out = [_line_row(cfg, r["service"], speed, r["grams"], r["bg"]) for r in rows]
    subtotal = sum(l["subtotal"] for l in out)
    pro_share = sum(l["pro_share"] for l in out)
    discount, applied = 0, ""
    code = (code or "").strip().upper()
    if code:
        c = coupon_by_code(cfg, code)
        if not c:
            raise HTTPException(400, "That code is not valid")
        base = coupon_base(c, out)
        if not base:
            raise HTTPException(400, "That code does not work for this service")
        first_svc = next(l["service"] for l in out if l["subtotal"] and coupon_base(c, [l]))
        discount, applied = check_coupon(c, base, first_svc, first_order, cstats or {}, at), c["code"].upper()
    fee = max(0, int((cfg.get("trust_fee") or {}).get("amount", 0)))
    g_ = cfg.get("gst") or {}
    gst_pct, svc_pct = float(g_.get("pct", 0)), float(g_.get("service_pct", 0))
    taxable = subtotal - discount + fee
    gp = gst_parts(subtotal, discount, pro_share, fee, gst_pct, svc_pct)
    first = out[0]
    return {"service": first["service"], "speed": speed, "est_grams": sum(l["grams"] for l in out), "billable_grams": sum(l["billable_grams"] for l in out), "pieces": sum(l["pieces"] for l in out), "rate": first["rate"],
            "subtotal": subtotal, "discount": discount, "coupon": applied, "ambassador": None, "fee": fee, "taxable": taxable, "gst_pct": gst_pct, "gst_service_pct": svc_pct, "pro_share": pro_share,
            "commission_pct": first["commission_pct"], "gst_service": gp["gst_service"], "gst_platform": gp["gst_platform"], "gst": gp["gst"], "payable": taxable + gp["gst"],
            "lines": out, "weigh_at_door": estimate}


def priced(cfg: dict, service: str, services: Optional[list], speed: str, est_grams: int = 0, **kw) -> dict:
    """The price at booking. The customer picks services, not a weight: the minimum load of each service picked is charged now and the real weight is billed after the Pro weighs at the door.
    A caller that still sends one service with a weight (est_grams) is priced on that weight, as before."""
    svcs = [s for s in (services or []) if s]
    if not svcs and service:
        svcs = [service]
    if est_grams and len(svcs) == 1 and not services:
        return quote_lines(cfg, [{"service": svcs[0], "grams": int(est_grams)}], speed, **kw)
    return quote_lines(cfg, svcs, speed, estimate=True, **kw)


def est_earning(cfg: dict, o: dict) -> int:
    """What the Pro is offered for an order before it is weighed: the Pro share of every line, or the one-service figure for an order made before orders held several services."""
    q = o.get("quote") or {}
    if len(q.get("lines") or []) > 1:
        return int(q.get("pro_share", 0))
    return pro_earning(cfg, o["service"], o["speed"], o["est_grams"])


def gst_parts(subtotal: int, discount: int, pro_share: int, fee: int, platform_pct: float, service_pct: float) -> dict:
    """Marketplace GST. The Pro's share of the price is the service provider's supply (service_pct). What is left of the price after any coupon,
    which is TezHelp's own service charge, plus the Trust & Safety Fee is TezHelp's supply (platform_pct)."""
    net = max(0, subtotal - discount)
    svc_base = min(max(0, pro_share), net)
    plat_base = net - svc_base + fee
    gs, gp = gst_of(svc_base, service_pct), gst_of(plat_base, platform_pct)
    return {"service_base": svc_base, "platform_base": plat_base, "gst_service": gs, "gst_platform": gp, "gst": gs + gp}


def pro_earning(cfg: dict, service: str, speed: str, grams: int) -> int:
    """What the Pro earns for this weight: the declared % of the price of the whole order."""
    e = kg_price(cfg, service, speed)
    return pro_part(price_of(service, billable_grams(grams, cfg, service, speed), e["customer"]), e["commission_pct"])


# ---------------------------------------------------------------- slots
def slots_for(cfg: dict, speed: str, at: Optional[datetime] = None) -> list:
    """Pickup slots a customer can book right now, as dicts with a date, start, end and the deliver-by time."""
    at = ist(at or now())
    out = []
    lead = timedelta(minutes=cfg["min_lead_minutes"][speed])
    cutoff = cfg["cutoff"][speed]
    ahead = max(1, int(cfg.get("advance_days", 15)))
    days = [at.date() + timedelta(days=n) for n in range(ahead + 1)]
    if speed == "tez":
        days = days[:2]                                  # Tez is for clothes needed soon: today and tomorrow
    if speed != "next_day" and at >= at_ist(at.date(), cutoff):
        days = days[1:]                                 # today's express cut-off has passed; later days are open
    for d in days:
        for s, e in cfg["slots"][speed]:
            start = at_ist(d, s)
            if start - at < lead:
                continue
            if speed == "next_day" and d == at.date() + timedelta(days=1) and at >= at_ist(at.date(), cutoff):
                continue                                # tomorrow's slots (morning too) close at the cutoff, 11:55 pm by default
            gap = (d - at.date()).days
            name = "Today" if gap == 0 else "Tomorrow" if gap == 1 else d.strftime("%a %-d %b")
            on = s not in (cfg.get("slots_off") or {}).get(speed, [])
            out.append({"date": d.isoformat(), "start": s, "end": e, "label": f"{name} {s}-{e}", "deliver_by": iso(deliver_by(cfg, speed, d, e)), "available": on, "note": "" if on else "Not available right now"})
    return out


def cancel_policy(cfg: dict, o: dict, at: Optional[datetime] = None) -> dict:
    """Can the customer cancel this order now, and what would it cost? {allowed, fee, free_until}"""
    at = at or now()
    rule = cfg.get("cancel") or {}
    stages = ("booked",) if rule.get("until") == "booked" else ("booked", "assigned")
    if o.get("status") not in stages:
        return {"allowed": False, "fee": 0, "free_until": None}
    free_until = parse(o["pickup_at"]) - timedelta(hours=float(rule.get("free_hours") or 0)) if o.get("pickup_at") else None
    fee = int(rule.get("fee") or 0)
    late = bool(free_until) and at > free_until
    return {"allowed": True, "fee": min(fee, int(o.get("paid") or 0)) if (fee and late) else 0, "free_until": iso(free_until) if free_until else None}


def reschedule_policy(cfg: dict, o: dict, at: Optional[datetime] = None) -> dict:
    """Can the customer move this order's pickup now? {allowed, left, why}"""
    at = at or now()
    rule = cfg.get("reschedule") or {}
    left = max(0, int(rule.get("max_times") or 0) - int(o.get("reschedules") or 0))
    if not rule.get("enabled", True):
        return {"allowed": False, "left": 0, "why": "Rescheduling is not available right now"}
    if o.get("status") not in ("booked", "assigned"):
        return {"allowed": False, "left": left, "why": "This order has already been picked up"}
    if left <= 0:
        return {"allowed": False, "left": 0, "why": "This order has already been rescheduled the most times it can be"}
    hrs = float(rule.get("min_hours") or 0)
    if parse(o["pickup_at"]) - at < timedelta(hours=hrs):
        return {"allowed": False, "left": left, "why": f"Pickup is too close to change. Rescheduling closes {hrs:g} hours before pickup"}
    return {"allowed": True, "left": left, "why": ""}


def deliver_by(cfg: dict, speed: str, pickup_day, slot_end: str = "") -> datetime:
    if speed == "tez":                                   # until the clothes are collected this is the latest it can be; the clock starts for real at pickup (see do_step)
        return at_ist(pickup_day, slot_end or cfg["cutoff"]["tez"]) + timedelta(minutes=int(cfg["tez_minutes"]))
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


# ---------------------------------------------------------------- wallet
# A customer's wallet is the ledger account cust_credit:<id>. Card and UPI money (Razorpay) only ever goes INTO the wallet; orders, extra
# charges and tips are then paid FROM the wallet. Refunds and credits go back into the wallet.
_wallet_locks: dict = {}


def month_bounds(at: Optional[datetime] = None) -> tuple:
    """Start and end (UTC) of the Indian calendar month that `at` falls in. Ambassador free kilos start again on the 1st."""
    a = ist(at or now())
    first = at_ist(a.date().replace(day=1), "00:00")
    nxt = a.date().replace(day=28) + timedelta(days=4)
    return first, at_ist(nxt.replace(day=1), "00:00")


async def ambassador_row(cid: str, at: Optional[datetime] = None) -> Optional[dict]:
    """The customer's ambassador record if they are an active ambassador at `at`. None when the program is off, or not valid."""
    t = iso(at or now())
    return await _db().ld_ambassadors.find_one({"customer_id": cid, "active": True, "starts_at": {"$lte": t}, "expires_at": {"$gt": t}}, {"_id": 0})


async def ambassador_used(cid: str, at: Optional[datetime] = None, exclude: str = "") -> dict:
    """Free grams already used this month, per service, by orders that are still on (a cancelled order gives its kilos back)."""
    a, b = month_bounds(at)
    used: dict = {}
    async for o in _db().ld_orders.find({"customer_id": cid, "status": {"$ne": "cancelled"}, "created_at": {"$gte": iso(a), "$lt": iso(b)}, "id": {"$ne": exclude}}, {"_id": 0, "service": 1, "quote.ambassador": 1, "final.ambassador": 1}):
        amb = (o.get("final") or o.get("quote") or {}).get("ambassador") or {}
        if amb.get("free_grams"):
            used[o["service"]] = used.get(o["service"], 0) + int(amb["free_grams"])
    return used


async def ambassador_context(cid: str, cfg: dict, at: Optional[datetime] = None, exclude: str = "") -> Optional[dict]:
    """What quote() needs for an ambassador: the free grams left this month for each service and the ambassador rate. None for everyone else."""
    pa = cfg.get("ambassador") or {}
    if not pa.get("enabled"):
        return None
    row = await ambassador_row(cid, at)
    if not row:
        return None
    used = await ambassador_used(cid, at, exclude)
    free = {sv: max(0, int(pa["free_grams"].get(sv, 0)) - used.get(sv, 0)) for sv in AMB_SERVICES}
    return {"free_left": free, "rate": {sv: int(pa["rate"].get(sv, 0)) for sv in AMB_SERVICES}, "row": row, "used": used}


async def wallet_balance(cid: str) -> int:
    return max(0, await balance(f"cust_credit:{cid}"))


async def wallet_spend(cid: str, amount: int, kind: str, ref: str, to_account: str):
    """Pay `amount` out of the wallet, or raise 402 saying how much to add. The lock stops two requests spending the same money."""
    if amount <= 0:
        return
    lock = _wallet_locks.setdefault(cid, asyncio.Lock())
    async with lock:
        bal = await wallet_balance(cid)
        if bal < amount:
            raise HTTPException(402, f"Add Rs {math.ceil((amount - bal) / 100)} to your wallet to continue")
        await post(kind, ref, [(f"cust_credit:{cid}", amount, 0), (to_account, 0, amount)])


async def wallet_add(cid: str, amount: int, kind: str, ref: str, from_account: str):
    if amount > 0:
        await post(kind, ref, [(from_account, amount, 0), (f"cust_credit:{cid}", 0, amount)])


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


GURGAON_PREFIX = "122"          # Gurugram pincodes (122001 to 122052)


def is_gurgaon(pincode) -> bool:
    return str(pincode or "").startswith(GURGAON_PREFIX)


def special_reaches(p: dict, pincode: str, lat=None, lng=None) -> bool:
    """Special access (granted by admin): a Pro may also take jobs outside her own pincode.
    She chooses either every job in Gurugram, or a radius in km around the home pin she saved. Without a granted flag this is always False."""
    s = p.get("special") or {}
    if not s.get("granted"):
        return False
    if s.get("all_gurgaon") and is_gurgaon(pincode):
        return True
    r = s.get("radius_km") or 0
    if r > 0 and None not in (p.get("lat"), p.get("lng"), lat, lng):
        return haversine_km((p["lat"], p["lng"]), (lat, lng)) <= r
    return False


async def pros_in(pincode: str, lat=None, lng=None) -> int:
    """Approved Pros who can take a job here (online or not: she will be offered it when she is online).
    That is Pros in this pincode, plus Pros with special access who reach it. Without a map pin (the pincode check on the landing page)
    a radius Pro counts for any Gurugram pincode; the exact check happens when the customer pins the address."""
    db = _db()
    n = await db.ld_pros.count_documents({"status": "active", "pincode": pincode})
    async for p in db.ld_pros.find({"status": "active", "special.granted": True, "pincode": {"$ne": pincode}}, {"_id": 0}):
        s = p["special"]
        if lat is None and lng is None:
            n += 1 if is_gurgaon(pincode) and (s.get("all_gurgaon") or (s.get("radius_km") or 0) > 0) else 0
        else:
            n += 1 if special_reaches(p, pincode, lat, lng) else 0
    return n
