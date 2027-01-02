"""Customer side of TezHelp laundry: availability, quotes, booking, tracking, rating, tips, problems, invoices. Prefix /api/laundry."""
import hashlib
import math
import os
import secrets
from datetime import timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
    from backend import ld_dispatch as D
    from backend import ld_mail as M
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C
    import ld_dispatch as D
    import ld_mail as M

orders_router = APIRouter(prefix="/api/laundry")
PHOTO_KEYS = ("bag", "stain", "scale", "door")


async def customer_only(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "customer":
        raise HTTPException(403, "Customers only")
    return user


def _clean(o: dict) -> dict:
    return {k: v for k, v in o.items() if k not in ("_id", "otp", "dispatch")}


# ---------------------------------------------------------------- public
async def _log_check(request, pin: str, ok: bool, n: int, src: str) -> None:
    """Remember that someone checked this pincode, so the admin can see how many people check and where. The visitor is a one-way hash of the network address and browser, never the address itself;
    the same visitor checking the same pincode again within 10 minutes counts once."""
    try:
        db = C._db()
        ip = (request.headers.get("x-forwarded-for", "") or (request.client.host if request.client else "")).split(",")[-1].strip()
        visitor = hashlib.sha256(f"{os.environ.get('JWT_SECRET', '')}|{ip}|{request.headers.get('user-agent', '')}".encode()).hexdigest()[:16]
        t = now()
        if await db.ld_pincode_checks.find_one({"visitor": visitor, "pincode": pin, "at": {"$gte": iso(t - timedelta(minutes=10))}}, {"_id": 1}):
            return
        await db.ld_pincode_checks.insert_one({"id": uid(), "pincode": pin, "serviceable": ok, "pros": n, "src": src[:12], "visitor": visitor, "at": iso(t)})
    except Exception:                       # counting must never stop the check itself
        pass


@orders_router.get("/availability")
async def availability(pincode: str, lat: Optional[float] = None, lng: Optional[float] = None, src: str = "", request: Request = None):
    """Can we pick up here? Yes when at least one approved Pro works this pincode, or has special access that reaches it.
    `src` says where the check came from (landing, booking) for the admin's numbers."""
    pin = valid_pincode(pincode)
    n = await pros_in(pin, lat, lng)
    if request is not None:
        await _log_check(request, pin, n > 0, n, "".join(ch for ch in src if ch.isalnum()))
    return {"pincode": pin, "serviceable": n > 0, "pros": n}


class WaitIn(BaseModel):
    pincode: str
    mobile: Optional[str] = None
    name: str = Field(default="", max_length=80)


@orders_router.post("/waitlist")
async def waitlist(body: WaitIn, request: Request):
    """Public on purpose: someone can ask to be told before they have an account. Signed-in customers need not send a mobile."""
    rate_limit(request, "ld_wait", 10)
    pin = valid_pincode(body.pincode)
    mobile = body.mobile
    name = body.name.strip()
    try:
        user = await current_user(request)
        mobile, name = mobile or user.get("mobile"), name or user.get("name", "")
    except HTTPException:
        pass
    if not mobile:
        raise HTTPException(400, "Enter your mobile number")
    mobile = normalize_mobile(mobile)
    db = C._db()
    if not await db.ld_waitlist.find_one({"pincode": pin, "mobile": mobile}):
        await db.ld_waitlist.insert_one({"id": uid(), "pincode": pin, "mobile": mobile, "name": name, "at": iso(now())})
    return {"ok": True}


@orders_router.get("/ambassador")
async def my_ambassador(user: dict = Depends(customer_only)):
    """The signed-in customer's ambassador benefit: how many free kilos are left this month for each service, and until when it is valid."""
    cfg = await get_config()
    amb = await C.ambassador_context(user["id"], cfg)
    if not amb:
        return {"active": False}
    pa, row = cfg["ambassador"], amb["row"]
    a, b = C.month_bounds()
    return {"active": True, "valid_until": row["expires_at"], "resets_on": iso(b), "free_grams": pa["free_grams"], "left_grams": amb["free_left"], "rate": pa["rate"]}


@orders_router.get("/prices")
async def prices():
    cfg = await get_config()
    return {"prices": {sv: cfg["prices"][sv] for sv in SERVICES}, "min_kg": cfg["min_grams"] // 1000, "max_kg": cfg["max_grams"] // 1000, "tips": cfg["tip_options"], "support_phone": cfg["support_phone"], "gst_pct": cfg["gst"]["pct"], "gst_service_pct": cfg["gst"].get("service_pct", 0), "trust_fee": cfg["trust_fee"]["amount"], "min_order_grams": {sv: {sp: C.min_order_grams(cfg, sv, sp) for sp in C.speeds_of(sv)} for sv in SERVICES}, "piece_grams": C.PIECE_GRAMS, "max_pieces": cfg["max_pieces"], "tez_minutes": cfg["tez_minutes"], "tez_hours": {"from": cfg["slots"]["tez"][0][0], "to": cfg["slots"]["tez"][-1][1]},
            "not_accepted": ["Leather", "Shoes", "Carpets", "Dry-clean-only clothes"], "coupons": [c["code"] for c in cfg["coupons"] if c.get("public") and coupon_state(c, {}) == "active"]}


@orders_router.get("/slots")
async def slots(speed: str = "next_day"):
    if speed not in C.ALL_SPEEDS:
        raise HTTPException(400, "Choose a speed")
    return slots_for(await get_config(), speed)


# ---------------------------------------------------------------- profile
async def profile(user: dict) -> dict:
    db = C._db()
    p = await db.ld_customers.find_one({"user_id": user["id"]}, {"_id": 0})
    if not p:
        p = {"user_id": user["id"], "pincode": "", "flat": "", "address": "", "landmark": "", "lat": None, "lng": None, "referral_code": "TZ" + secrets.token_hex(2).upper() + user["id"][:2].upper(), "created_at": iso(now())}
        await db.ld_customers.insert_one(dict(p))
    return p


async def credit_balance(user_id: str) -> int:
    return max(0, await C.balance(f"cust_credit:{user_id}"))


class MeIn(BaseModel):
    pincode: str
    flat: str = Field(min_length=1, max_length=40)          # house or flat number
    address: str = Field(min_length=6, max_length=200)      # building, street, area, city
    landmark: str = Field(default="", max_length=120)
    lat: float
    lng: float
    referral_code: Optional[str] = None


@orders_router.get("/me")
async def me(user: dict = Depends(customer_only)):
    p = await profile(user)
    serviceable = bool(p.get("pincode")) and await pros_in(p["pincode"], p.get("lat"), p.get("lng")) > 0
    return {**{k: v for k, v in p.items() if k not in ("_id", "ratings")}, "serviceable": serviceable, "credits": await credit_balance(user["id"]), "name": user["name"], "mobile": user["mobile"]}


@orders_router.put("/me")
async def save_me(body: MeIn, user: dict = Depends(customer_only)):
    db = C._db()
    pin = valid_pincode(body.pincode)
    lat, lng = valid_point(body.lat, body.lng)
    if await pros_in(pin, lat, lng) == 0:
        raise HTTPException(409, "NOT_SERVICEABLE")
    p = await profile(user)
    sets = {"pincode": pin, "flat": body.flat.strip(), "address": body.address.strip(), "landmark": body.landmark.strip(), "lat": lat, "lng": lng}
    code = (body.referral_code or "").strip().upper()
    if code and not p.get("referred_by"):
        ref = await db.ld_customers.find_one({"referral_code": code})
        if not ref or ref["user_id"] == user["id"]:
            raise HTTPException(400, "That referral code is not valid")
        if await db.ld_orders.find_one({"customer_id": user["id"]}):
            raise HTTPException(400, "A referral code can only be added before your first order")
        sets["referred_by"] = ref["user_id"]
    await db.ld_customers.update_one({"user_id": user["id"]}, {"$set": sets})
    return await me(user)


# ---------------------------------------------------------------- quote and book
class QuoteIn(BaseModel):
    service: str = ""                                   # one service (older apps), or
    services: list[str] = Field(default_factory=list, max_length=3)      # one or more services: the customer picks services and never a weight
    speed: str
    est_grams: int = Field(default=0, ge=0, le=60000)    # only for an older app that still sends a weight
    code: str = ""


async def _quote(user: dict, b: QuoteIn) -> dict:
    cfg = await get_config()
    first = not await C._db().ld_orders.find_one({"customer_id": user["id"], "status": {"$ne": "cancelled"}})
    stats = await coupon_stats(b.code, user["id"]) if (b.code or "").strip() else None
    amb = await C.ambassador_context(user["id"], cfg)
    return C.priced(cfg, b.service, b.services, b.speed, b.est_grams, first_order=first, code=b.code, cstats=stats, amb=amb)


async def pay_now(q: dict) -> int:
    """What is taken when the order is placed. A customer who only picked services pays a small booking amount (it counts towards the final bill, and the minimum load is
    billed if the real load is lighter); an older app that sent a weight still pays the whole estimate."""
    if not q.get("weigh_at_door"):
        return int(q["payable"])
    return min(int(q["payable"]), max(0, int((await get_config()).get("booking_deposit", 4900))))


@orders_router.post("/quote")
async def quote_ep(body: QuoteIn, user: dict = Depends(customer_only)):
    q = await _quote(user, body)
    bal = await wallet_balance(user["id"])
    now_pay = await pay_now(q)
    return {**q, "wallet": bal, "pay_now": now_pay, "shortfall": max(0, now_pay - bal)}


def _coupon_headline(c: dict) -> str:
    off = f"{c.get('percent'):g}% off" + (f", up to Rs {int(c['max_discount']) // 100}" if c.get("max_discount") else "") if c.get("type") == "percent" else f"Rs {int(c.get('amount', 0)) // 100} off"
    if int(c.get("per_user_limit") or 1) > 1:
        off += f" your first {int(c['per_user_limit'])} orders"
    bits = []
    if c.get("min_order"):
        bits.append(f"on orders of Rs {int(c['min_order']) // 100} or more")
    if c.get("first_order_only"):
        bits.append("first order only")
    if c.get("services"):
        bits.append("for " + " and ".join(SERVICE_NAMES.get(s, s) for s in c["services"]))
    if c.get("expires_at"):
        bits.append(f"valid till {datetime.fromisoformat(c['expires_at']).strftime('%-d %b')}")
    return off + (" " + ", ".join(bits) if bits else "")


SERVICE_NAMES = {"wash_fold": "wash and fold", "wash_iron": "wash and iron", "iron_piece": "ironing", "iron_only": "iron only"}


@orders_router.post("/coupons/available")
async def available_coupons(body: QuoteIn, user: dict = Depends(customer_only)):
    """The coupons this customer can see for the order they are building: the ones that work now first, the others with the reason they do not (a higher minimum, first order only, ...)."""
    cfg = await get_config()
    first = not await C._db().ld_orders.find_one({"customer_id": user["id"], "status": {"$ne": "cancelled"}})
    try:
        lines = C.priced(cfg, body.service, body.services, body.speed, body.est_grams, enforce_min=False)["lines"]
    except HTTPException:
        return []
    subtotal = sum(l["subtotal"] for l in lines)
    primary = lines[0]["service"]
    out = []
    for c in cfg["coupons"]:
        if not c.get("public"):
            continue
        stats = await coupon_stats(c["code"], user["id"])
        if coupon_state(c, stats) != "active" or stats["user_uses"] >= int(c.get("per_user_limit") or 1):
            continue                                                    # not live, fully used, or this customer already used it: nothing to show
        try:
            d, why = check_coupon(c, C.coupon_base(c, lines) or subtotal, primary, first, stats), ""
        except HTTPException as e:
            d, why = 0, str(e.detail)
        if c.get("first_order_only") and not first:
            continue                                                    # never available to this customer: do not tease it
        out.append({"code": c["code"], "title": _coupon_headline(c), "note": c.get("note", ""), "eligible": not why, "saving": d, "reason": why})
    return sorted(out, key=lambda x: (not x["eligible"], -x["saving"]))


class OrderIn(QuoteIn):
    slot_date: str
    slot_start: str
    care_notes: str = Field(default="", max_length=300)


@orders_router.post("/orders")
async def book(body: OrderIn, request: Request, user: dict = Depends(customer_only)):
    rate_limit(request, f"ld_book:{user['id']}", 20, 3600)
    db = C._db()
    p = await profile(user)
    if not p.get("pincode") or not p.get("flat") or p.get("lat") is None:
        raise HTTPException(400, "Add your address and pin it on the map first")
    if await pros_in(p["pincode"], p.get("lat"), p.get("lng")) == 0:
        raise HTTPException(409, "NOT_SERVICEABLE")
    cfg = await get_config()
    slot = next((s for s in slots_for(cfg, body.speed) if s["date"] == body.slot_date and s["start"] == body.slot_start), None)
    if not slot or not slot.get("available", True):
        raise HTTPException(400, "That pickup time is no longer available. Pick another.")
    q = await _quote(user, body)
    oid = uid()
    charge = await pay_now(q)
    if await wallet_balance(user["id"]) < charge:
        raise HTTPException(402, f"Add Rs {math.ceil((charge - await wallet_balance(user['id'])) / 100)} to your wallet to book")
    use_id = await redeem_coupon(cfg, q, oid, user) if q["coupon"] else None
    try:
        await wallet_spend(user["id"], charge, "order_pay", oid, f"order_paid:{oid}")        # pay the estimate now; any difference is settled after weighing
    except HTTPException:
        if use_id:
            await db.ld_coupon_uses.delete_one({"id": use_id})
        raise
    start = at_ist(datetime.fromisoformat(slot["date"]).date(), slot["start"])
    o = {"id": oid, "no": await next_order_no(), "customer_id": user["id"], "customer_name": user["name"], "customer_mobile": user["mobile"],
         "pincode": p["pincode"], "flat": p["flat"], "address": p["address"], "landmark": p.get("landmark", ""), "lat": p["lat"], "lng": p["lng"], "service": q["service"], "services": [l["service"] for l in q["lines"]], "weigh_at_door": True, "speed": body.speed, "est_grams": q["est_grams"],
         "slot": {"date": slot["date"], "start": slot["start"], "end": slot["end"], "label": slot["label"]}, "pickup_at": iso(start), "deliver_by": slot["deliver_by"],
         "care_notes": body.care_notes.strip(), "coupon": q["coupon"], "quote": q, "paid": charge, "balance_due": 0, "status": "booked", "pro_id": None, "pro_earning": 0,
         "photos": {}, "late_risk": False, "otp": f"{secrets.randbelow(9000) + 1000}", "tip": 0, "created_at": iso(now()), "updated_at": iso(now())}
    await db.ld_orders.insert_one(dict(o))
    await db.ld_order_events.insert_one({"id": uid(), "order_id": oid, "at": iso(now()), "from": "", "to": "booked", "actor_role": "customer", "actor_id": user["id"], "actor_name": user["name"], "note": "Order placed"})
    await notify(user["id"], "booking_confirmed", "Order booked", f"{o['no']}: pickup {slot['label']}.", f"/orders/{oid}")
    M.fire(f"New booking {o['no']}: {C.lines_text(q['lines'])}, Rs {q['payable'] // 100}",
           f"A customer has booked a laundry pickup.\n\nOrder: {o['no']}\nCustomer: {user['name']} ({user['mobile']})\nService: {' + '.join(C.SERVICE_LABEL[x['service']] for x in q['lines'])}, {body.speed.replace('_', ' ')}\n"
           f"Minimum load charged now: {C.lines_text(q['lines'])}; the Pro weighs at the door and the real weight is billed\nPaid: Rs {charge // 100} now (estimate Rs {q['payable'] // 100})\nPickup: {slot['label']}\nArea: {p['pincode']}, {p['flat']}, {p['address']}\n\nOpen the admin dashboard: https://app.tezhelp.com/admin")
    await D.advance(oid)
    return await order_view(await db.ld_orders.find_one({"id": oid}, {"_id": 0}), customer=True)


# ---------------------------------------------------------------- read
async def pro_card(pro_id: Optional[str]) -> Optional[dict]:
    if not pro_id:
        return None
    p = await C._db().ld_pros.find_one({"id": pro_id}, {"_id": 0})
    if not p:
        return None
    return {"id": p["id"], "name": p["name"], "level": p.get("level", "New"), "rating": round(p["rating_sum"] / p["rating_n"], 1) if p.get("rating_n") else None, "jobs": p.get("total_n", 0)}


async def order_view(o: dict, customer: bool = False) -> dict:
    db = C._db()
    ev = [{"at": e["at"], "to": e.get("to"), "kind": e.get("kind", ""), "note": e.get("note", ""), "by": e.get("actor_name", "")} async for e in db.ld_order_events.find({"order_id": o["id"]}, {"_id": 0}).sort("at", 1)]
    cfg = await get_config()
    out = _clean(o)
    pro_phone = ""
    if customer and o.get("pro_id") and o["status"] in C.ACTIVE_STATUSES:       # the Pro's real number, only while the order is live
        pp = await db.ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0, "mobile": 1})
        pro_phone = (pp or {}).get("mobile", "") if str((pp or {}).get("mobile", "")).startswith("+") else ""
    if customer and o.get("source") == "pilot":
        try:                                                  # the payment link and QR are shown after pickup, in the app too
            from backend.ld_pilot import pay_block, pro_stage
        except ImportError:
            from ld_pilot import pay_block, pro_stage
        out["pay"] = pay_block(cfg, o)
        out["pro_stage"] = pro_stage(o)
    out.update(events=ev, pro=await pro_card(o.get("pro_id")), maps_url=maps_url(o.get("lat"), o.get("lng")), masked_number=cfg["masked_number"], pro_phone=pro_phone)
    cp, rp = cancel_policy(cfg, o), reschedule_policy(cfg, o)
    out.update(can_cancel=cp["allowed"], cancel_fee=cp["fee"], free_cancel_until=cp["free_until"], cancel_fee_rule=int((cfg.get("cancel") or {}).get("fee") or 0), can_reschedule=rp["allowed"], reschedules_left=rp["left"], reschedule_why=rp["why"])
    if customer:
        out.pop("pro_earning", None)
        out["otp"] = o.get("otp") if o["status"] in ("out_for_delivery", "ready") else None
        out["can_report"] = o["status"] in ("delivered", "closed") and bool(o.get("delivered_at")) and now() <= parse(o["delivered_at"]) + timedelta(hours=cfg["problem_window_hours"])
    return out


@orders_router.get("/orders")
async def my_orders(user: dict = Depends(customer_only)):
    return [_clean(o) async for o in C._db().ld_orders.find({"customer_id": user["id"]}, {"_id": 0}).sort("created_at", -1).limit(100)]


@orders_router.get("/orders/last")
async def last(user: dict = Depends(customer_only)):
    o = await C._db().ld_orders.find_one({"customer_id": user["id"], "status": {"$ne": "cancelled"}}, {"_id": 0}, sort=[("created_at", -1)])
    return {"service": o["service"], "services": [l["service"] for l in C.order_lines(o)], "speed": o["speed"], "est_grams": o["est_grams"], "care_notes": o.get("care_notes", "")} if o else None


async def _mine(oid: str, user: dict) -> dict:
    o = await C._db().ld_orders.find_one({"id": oid, "customer_id": user["id"]}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Order not found")
    return o


@orders_router.get("/orders/{oid}")
async def one(oid: str, user: dict = Depends(customer_only)):
    return await order_view(await _mine(oid, user), customer=True)


@orders_router.post("/orders/{oid}/cancel")
async def cancel(oid: str, user: dict = Depends(customer_only)):
    o = await _mine(oid, user)
    cp = cancel_policy(await get_config(), o)
    if not cp["allowed"]:
        raise HTTPException(409, "This order can't be cancelled here any more. Contact support.")
    await cancel_order(o, user, "Cancelled by customer" + (f", cancellation fee Rs {cp['fee'] / 100:g}" if cp["fee"] else ""), fee=cp["fee"])
    return await order_view(await C._db().ld_orders.find_one({"id": oid}, {"_id": 0}), customer=True)


class RescheduleIn(BaseModel):
    slot_date: str
    slot_start: str


@orders_router.post("/orders/{oid}/reschedule")
async def reschedule(oid: str, body: RescheduleIn, request: Request, user: dict = Depends(customer_only)):
    """Move the pickup to another open slot. An assigned Pro is released and the order is offered again for the new time."""
    rate_limit(request, f"ld_resched:{user['id']}", 20, 3600)
    db = C._db()
    o = await _mine(oid, user)
    cfg = await get_config()
    rp = reschedule_policy(cfg, o)
    if not rp["allowed"]:
        raise HTTPException(409, rp["why"])
    slot = next((s for s in slots_for(cfg, o["speed"]) if s["date"] == body.slot_date and s["start"] == body.slot_start), None)
    if not slot or not slot.get("available", True):
        raise HTTPException(400, "That pickup time is not available. Pick another.")
    if slot["date"] == (o.get("slot") or {}).get("date") and slot["start"] == (o.get("slot") or {}).get("start"):
        raise HTTPException(400, "That is already your pickup time")
    start = at_ist(datetime.fromisoformat(slot["date"]).date(), slot["start"])
    sets = {"slot": {"date": slot["date"], "start": slot["start"], "end": slot["end"], "label": slot["label"]}, "pickup_at": iso(start), "deliver_by": slot["deliver_by"], "late_risk": False, "updated_at": iso(now())}
    released = o["status"] == "assigned"
    if released:
        sets.update(status="booked", pro_id=None, pro_earning=0, dispatch=None)
    await db.ld_orders.update_one({"id": oid}, {"$set": sets, "$inc": {"reschedules": 1}})
    await db.ld_offers.update_many({"order_id": oid, "status": "pending"}, {"$set": {"status": "expired"}})
    old = (o.get("slot") or {}).get("label", "")
    await db.ld_order_events.insert_one({"id": uid(), "order_id": oid, "at": iso(now()), "from": o["status"], "to": "booked" if released else o["status"], "kind": "reschedule", "actor_role": "customer", "actor_id": user["id"], "actor_name": user["name"], "note": f"Pickup moved from {old} to {slot['label']}"})
    if released and o.get("pro_id"):
        p = await db.ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0})
        if p:
            await notify(p["user_id"], "booking_update", "Pickup time changed", f"{o['no']}: the customer moved the pickup. The job was released.", "/pro", must_see=True)
    await notify(user["id"], "booking_update", "Pickup time changed", f"{o['no']}: pickup is now {slot['label']}.", f"/orders/{oid}")
    M.fire(f"Pickup rescheduled {o['no']}", f"{user['name']} ({user['mobile']}) moved {o['no']} from {old} to {slot['label']}." + (" The Pro was released and the order is open again." if released else ""))
    await D.advance(oid)
    return await order_view(await db.ld_orders.find_one({"id": oid}, {"_id": 0}), customer=True)


async def redeem_coupon(cfg: dict, q: dict, oid: str, user: dict) -> str:
    """Record the use before taking payment, then check the limits again so two orders at the same moment cannot both take the last use."""
    db = C._db()
    c = coupon_by_code(cfg, q["coupon"]) or {}
    use = {"id": uid(), "code": q["coupon"], "order_id": oid, "customer_id": user["id"], "customer_name": user["name"], "customer_mobile": user["mobile"],
           "discount": q["discount"], "at": iso(now()), "status": "used"}
    await db.ld_coupon_uses.insert_one(dict(use))
    st = await coupon_stats(q["coupon"], user["id"])
    over = (c.get("usage_limit") and st["uses"] > int(c["usage_limit"])) or st["user_uses"] > int(c.get("per_user_limit") or 1) or (c.get("budget") and st["spent"] > int(c["budget"]))
    if over:
        await db.ld_coupon_uses.delete_one({"id": use["id"]})
        raise HTTPException(400, "That code has just been fully used")
    return use["id"]


async def cancel_order(o: dict, actor: dict, note: str, fee: int = 0):
    db = C._db()
    await db.ld_coupon_uses.update_many({"order_id": o["id"], "status": "used"}, {"$set": {"status": "released", "released_at": iso(now())}})
    pilot = o.get("source") == "pilot"          # a pilot customer has no wallet: what was received stays on the order until the admin records the refund
    if o.get("paid") and not pilot:          # what the customer paid goes back into their wallet, less any cancellation fee the rules charge (never more than was paid)
        fee = max(0, min(int(fee), int(o["paid"])))
        await post("cancel_refund", o["id"], [(f"order_paid:{o['id']}", o["paid"], 0), (f"cust_credit:{o['customer_id']}", 0, o["paid"] - fee), ("cancel_fee_revenue", 0, fee)])
    await db.ld_offers.update_many({"order_id": o["id"], "status": "pending"}, {"$set": {"status": "cancelled"}})
    await move(o, "cancelled", actor, note, {"balance_due": 0} if pilot else {"paid": 0, "balance_due": 0})
    if o.get("pro_id"):
        p = await db.ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0})
        if p:
            await notify(p["user_id"], "booking_update", "Job cancelled", f"{o['no']} was cancelled.", "/pro", must_see=True)


# ---------------------------------------------------------------- pay the extra after weighing
@orders_router.post("/orders/{oid}/pay-due")
async def pay_due(oid: str, user: dict = Depends(customer_only)):
    """The laundry weighed more than booked: pay the difference from the wallet (the app tops the wallet up first if it is short)."""
    o = await _mine(oid, user)
    due = o.get("balance_due", 0)
    if due <= 0:
        raise HTTPException(409, "Nothing more to pay on this order")
    if await wallet_balance(user["id"]) < due:
        raise HTTPException(402, f"Add Rs {math.ceil((due - await wallet_balance(user['id'])) / 100)} to your wallet to pay")
    got = await C._db().ld_orders.find_one_and_update({"id": oid, "balance_due": {"$gt": 0}}, {"$set": {"balance_due": 0}})      # one payment only, even if tapped twice
    if not got:
        raise HTTPException(409, "Nothing more to pay on this order")
    try:
        await wallet_spend(user["id"], due, "order_due", oid, f"order_paid:{oid}")
    except HTTPException:
        await C._db().ld_orders.update_one({"id": oid}, {"$set": {"balance_due": due}})
        raise
    await clear_due(got, due, "paid")
    return await order_view(await C._db().ld_orders.find_one({"id": oid}, {"_id": 0}), customer=True)


async def clear_due(o: dict, due: int, how: str):
    """The extra has been paid (or waived by TezHelp). The delivery time moves back by however long the order waited, so the Pro is not marked late for it."""
    db = C._db()
    waited = now() - parse(o["due_at"]) if o.get("due_at") else timedelta(0)
    sets = {"due_cleared_at": iso(now()), "updated_at": iso(now())}
    if how == "paid":
        sets["paid"] = o.get("paid", 0) + due
    else:
        sets["waived"] = due
    if waited > timedelta(0) and o.get("deliver_by"):
        sets["deliver_by"] = iso(parse(o["deliver_by"]) + waited)
    await db.ld_orders.update_one({"id": o["id"]}, {"$set": sets})
    await db.ld_order_events.insert_one({"id": uid(), "order_id": o["id"], "at": iso(now()), "from": "", "to": "", "kind": "due_" + how, "actor_role": "customer" if how == "paid" else "admin", "actor_id": "", "actor_name": "", "note": f"Extra Rs {due // 100} {how}"})
    if o.get("pro_id"):
        p = await db.ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0})
        if p:
            await notify(p["user_id"], "booking_update", "You can deliver now", f"{o['no']}: the extra payment is done. Start delivery.", f"/pro/job/{o['id']}", must_see=True)


# ---------------------------------------------------------------- rate, tip, problem
class RateIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=300)
    favourite: bool = False


@orders_router.post("/orders/{oid}/rate")
async def rate(oid: str, body: RateIn, user: dict = Depends(customer_only)):
    o = await _mine(oid, user)
    if o["status"] not in ("delivered", "closed") or o.get("rating"):
        raise HTTPException(409, "You can rate a delivered order once")
    db = C._db()
    cfg = await get_config()
    await db.ld_orders.update_one({"id": oid}, {"$set": {"rating": body.stars, "rating_comment": body.comment.strip()}})
    pts = cfg["points"]
    delta = pts["rating_5"] if body.stars == 5 else pts["rating_4"] if body.stars == 4 else pts["rating_3"] if body.stars == 3 else pts["rating_low"]
    await db.ld_pros.update_one({"id": o["pro_id"]}, {"$inc": {"rating_sum": body.stars, "rating_n": 1}})
    await D.add_points(o["pro_id"], delta, f"{body.stars} star")
    cust = await db.ld_customers.find_one({"user_id": user["id"]}) or {}
    cs = {f"ratings.{o['pro_id']}": body.stars}
    if body.favourite or body.stars == 5:
        cs["favourite_pro"] = o["pro_id"]
    elif body.stars <= 3 and cust.get("favourite_pro") == o["pro_id"]:
        cs["favourite_pro"] = None
    await db.ld_customers.update_one({"user_id": user["id"]}, {"$set": cs})
    if body.stars <= 2:
        await D.raise_alert("low_rating", oid, f"{o['no']}: rated {body.stars} star", str(body.stars))
    if o["status"] == "delivered":
        await move(await db.ld_orders.find_one({"id": oid}, {"_id": 0}), "closed", user, "Rated")
    return {"ok": True}


class TipIn(BaseModel):
    amount: int = Field(ge=1000, le=200000)


@orders_router.post("/orders/{oid}/tip")
async def tip(oid: str, body: TipIn, user: dict = Depends(customer_only)):
    o = await _mine(oid, user)
    if o["status"] not in ("delivered", "closed") or o.get("tip"):
        raise HTTPException(409, "You can tip once, after delivery")
    amt = body.amount - body.amount % 100
    cfg = await get_config()
    await wallet_spend(user["id"], amt, "tip", oid, f"pro_payable:{o['pro_id']}")
    await C._db().ld_orders.update_one({"id": oid}, {"$set": {"tip": amt}})
    await D.add_points(o["pro_id"], cfg["points"]["tip"], "tip")
    p = await C._db().ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0})
    if p:
        await notify(p["user_id"], "booking_update", "You got a tip", f"Rs {amt // 100} tip for {o['no']}. 100% is yours.", "/pro")
    return {"ok": True, "tip": amt}


PROBLEMS = ("damage", "missing", "stain", "late", "redo")


class ProblemIn(BaseModel):
    kind: str
    text: str = Field(default="", max_length=500)
    photos: List[str] = []
    claimed: int = Field(default=0, ge=0, le=1000000)


@orders_router.post("/orders/{oid}/problem")
async def problem(oid: str, body: ProblemIn, user: dict = Depends(customer_only)):
    o = await _mine(oid, user)
    cfg = await get_config()
    if body.kind not in PROBLEMS:
        raise HTTPException(400, "Choose what went wrong")
    if not o.get("delivered_at") or now() > parse(o["delivered_at"]) + timedelta(hours=cfg["problem_window_hours"]):
        raise HTTPException(409, "Problems can be reported within 48 hours of delivery")
    db = C._db()
    if await db.ld_claims.find_one({"order_id": oid, "status": "open"}):
        raise HTTPException(409, "You already have an open problem on this order")
    cl = {"id": uid(), "order_id": oid, "order_no": o["no"], "customer_id": user["id"], "pro_id": o["pro_id"], "kind": body.kind, "text": body.text.strip(), "photos": body.photos[:6],
          "claimed": body.claimed, "status": "open", "at": iso(now())}
    await db.ld_claims.insert_one(dict(cl))
    if o["status"] == "delivered":
        await move(o, "claim_open", user, f"Problem: {body.kind}")
    else:
        await db.ld_orders.update_one({"id": oid}, {"$set": {"status": "claim_open", "updated_at": iso(now())}})
        await C.event(oid, "claim", user, f"Problem: {body.kind}")
    await D.raise_alert("claim", oid, f"{o['no']}: {body.kind} reported", cl["id"])
    return {k: v for k, v in cl.items() if k != "_id"}


# ---------------------------------------------------------------- invoice
def invoice_pdf(o: dict, cust: dict, gst: Optional[dict] = None) -> bytes:
    from fpdf import FPDF
    q = o.get("final") or o["quote"]
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 10, "TezHelp - Tax invoice", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    gst = gst or {}
    head = [f"Order {o['no']}"] + ([f"TezHelp Hospitality, GSTIN: {gst['gstin']}"] if gst.get("gstin") else []) + ([f"SAC: {gst.get('service_sac', '999711')} (laundry service), {gst.get('sac', '999799')} (platform fee)"] if o.get("final", o["quote"]).get("gst") else [])
    for line in (*head, f"Date: {ist(parse(o.get('delivered_at') or o['created_at'])).strftime('%d %b %Y')}", f"Customer: {cust.get('name', '')}", f"Address: {o['flat']}, {o.get('address', '')} {o.get('pincode', '')}"):
        pdf.cell(0, 7, line, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    rows = [(f"{SERVICE_LABEL[l['service']]} ({C.SPEED_LABEL[o['speed']]}) {C.qty_text(l['service'], l['billable_grams'])} x Rs {l['rate'] / 100:g}", l["subtotal"]) for l in (q.get("lines") or [])
            if l.get("subtotal")] or [(f"{SERVICE_LABEL[o['service']]} ({C.SPEED_LABEL[o['speed']]}) {C.qty_text(o['service'], q['billable_grams'])} x Rs {q['rate'] / 100:g}", q["subtotal"])]
    rows.append(("Pickup and delivery", 0))
    if q.get("discount"):
        rows.append((f"Discount {q.get('coupon', '')}", -q["discount"]))
    if q.get("fee"):
        rows.append(("Trust & Safety Fee", q["fee"]))
    shown = [(label, amt, True) for label, amt in rows]
    if q.get("gst"):
        shown.append(("Taxable value (before GST)", q.get("taxable", q["subtotal"] - q.get("discount", 0)), False))     # a sub-total: not added again
        shown.append((f"  of which the service provider's charge", q.get("pro_share", 0), False))
        if q.get("gst_service"):
            shown.append((f"GST @ {q['gst_service_pct']:g}% on the service provider's charge", q["gst_service"], True))
        if q.get("gst_platform"):
            shown.append((f"GST @ {q['gst_pct']:g}% on TezHelp service charges and the Trust & Safety Fee", q["gst_platform"], True))
    if o.get("tip"):
        shown.append(("Tip to your Laundry Pro (not taxed)", o["tip"], True))
    for label, amt, _ in shown:
        pdf.cell(130, 7, label)
        pdf.cell(0, 7, f"Rs {amt / 100:.2f}", new_x="LMARGIN", new_y="NEXT", align="R")
    pdf.set_font("Helvetica", "B", 12)
    total = sum(a for _, a, add in shown if add)
    pdf.cell(130, 9, "Total paid")
    pdf.cell(0, 9, f"Rs {total / 100:.2f}", new_x="LMARGIN", new_y="NEXT", align="R")
    return bytes(pdf.output())


@orders_router.get("/orders/{oid}/invoice.pdf")
async def invoice(oid: str, user: dict = Depends(customer_only)):
    o = await _mine(oid, user)
    if o["status"] not in ("delivered", "closed", "claim_open"):
        raise HTTPException(409, "The invoice is ready after delivery")
    return Response(invoice_pdf(o, user, (await get_config()).get("gst")), media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{o["no"]}.pdf"'})
