"""Pilot: orders taken over WhatsApp or from a public link (no login), paid by a UPI QR that the admin marks as paid, assigned to a Pro by the admin,
and followed by the customer on a tracking link. Public prefix /api/laundry/pilot, admin prefix /api/laundry/admin/pilot."""
import io
import re
import secrets
import urllib.parse
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
    from backend import ld_mail as M
    from backend import ld_orders as O
    from backend.core import optional_user, rate_limit
    from backend.partners import admin_only
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C
    import ld_mail as M
    import ld_orders as O
    from core import optional_user, rate_limit
    from partners import admin_only

pilot_router = APIRouter(prefix="/api/laundry/pilot")
admin_pilot_router = APIRouter(prefix="/api/laundry/admin/pilot")

ATTR_KEYS = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "fbclid")
STAGES = [("booked", "Order received"), ("assigned", "Laundry Pro assigned"), ("picked_up", "Clothes collected and weighed"), ("washing", "Being washed and folded"),
          ("ready", "Ready for delivery"), ("out_for_delivery", "On the way to you"), ("delivered", "Delivered")]
STAGE_AT = {k: i for i, (k, _) in enumerate(STAGES)}
STAGE_AT["closed"] = STAGE_AT["claim_open"] = STAGE_AT["delivered"]


def mobile10(s: str) -> str:
    d = "".join(ch for ch in (s or "") if ch.isdigit())[-10:]
    if len(d) != 10 or d[0] not in "6789":
        raise HTTPException(400, "Enter a 10 digit mobile number")
    return d


def urls(cfg: dict, o: dict) -> dict:
    p = cfg["pilot"]
    site, api = p["site_url"].rstrip("/"), p["api_url"].rstrip("/")
    tok = o.get("track_token", "")
    return {"track_url": f"{site}/t/{tok}", "qr_url": f"{api}/api/laundry/pilot/track/{tok}/qr.png", "order_url": f"{site}/order"}


def money(o: dict) -> dict:
    """What the customer owes for this order, what has been received, what is still due and what must be given back."""
    cancelled = o["status"] == "cancelled"
    target = 0 if cancelled else int((o.get("final") or o["quote"])["payable"])
    paid = int(o.get("paid", 0))
    return {"target": target, "paid": paid, "due": max(0, target - paid), "refund_due": max(0, paid - target), "final": bool(o.get("final"))}


def upi_link(cfg: dict, o: dict, amount: int) -> str:
    p = cfg["pilot"]
    if not p.get("upi_id") or amount <= 0:
        return ""
    q = {"pa": p["upi_id"], "pn": p.get("payee") or "TezHelp", "am": f"{amount / 100:.2f}", "cu": "INR", "tn": f"TezHelp {o['no']}"}
    return "upi://pay?" + "&".join(f"{k}={urllib.parse.quote(v, safe='@.-')}" for k, v in q.items())      # the @ in a UPI ID stays as it is, as UPI apps expect


PAY_AFTER = ("picked_up", "washing", "ready", "out_for_delivery", "delivered", "closed", "claim_open")


def pay_block(cfg: dict, o: dict) -> dict:
    """The UPI link and QR are shown to the customer only once the clothes are collected and weighed, when the real bill is known."""
    m = money(o)
    link = upi_link(cfg, o, m["due"]) if o["status"] in PAY_AFTER and o.get("final") else ""
    return {"upi_link": link, "qr_url": urls(cfg, o)["qr_url"] if link else "", "due": m["due"]}


def pro_stage(o: dict) -> str:
    st = o.get("steps") or {}
    return "" if o["status"] != "assigned" else ("reached" if "reached" in st else ("on_the_way" if "start" in st else ""))


def wa_link(cfg: dict) -> str:
    p = cfg["pilot"]
    num = "".join(ch for ch in p.get("whatsapp", "") if ch.isdigit())
    if not num:
        return ""
    text = (p.get("greeting") or "").replace("{order_link}", f"{p['site_url'].rstrip('/')}/order")
    return f"https://wa.me/{num}?text={urllib.parse.quote(text)}"


class PilotOrderIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mobile: str = Field(min_length=10, max_length=16)
    flat: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=3, max_length=200)
    landmark: str = Field(default="", max_length=100)
    pincode: str = Field(pattern=r"^\d{6}$")
    service: str = ""
    services: list[str] = Field(default_factory=list, max_length=3)      # what the customer picked: services, no weight (the Pro weighs at the door)
    speed: str
    est_grams: int = Field(default=0, ge=0, le=60000)
    slot_date: str
    slot_start: str
    code: str = Field(default="", max_length=30)
    attribution: dict = Field(default_factory=dict)        # utm tags and fbclid from the ad that brought the customer
    care_notes: str = Field(default="", max_length=300)
    lat: Optional[float] = None                    # the customer's shared location: the Pro opens it in Maps
    lng: Optional[float] = None


async def guest_for(name: str, m10: str) -> dict:
    """The customer record behind a pilot order. It never logs in: its mobile is a placeholder so nobody can register onto it."""
    db = C._db()
    u = await db.users.find_one({"pilot_mobile": m10}, {"_id": 0, "pin_hash": 0})
    if u:
        return u
    u = {"id": uid(), "name": name.strip(), "mobile": f"pilot:{m10}", "pilot_mobile": m10, "email": None, "role": "customer", "status": "guest", "source": "pilot", "notif_prefs": {}, "session_version": 0, "created_at": iso(now())}
    await db.users.insert_one(dict(u))
    return u


WELCOME = "WELCOME"            # the new-customer offer; partner codes give the same discount and share its allowance of 3 discounted orders per customer
PARTNER_ORDERS = 3
PARTNER_FIRST_PAISE, PARTNER_REPEAT_PAISE = 5000, 1000       # what a partner earns for a completed first order and for each completed repeat order
PARTNER_REPEAT_DAYS = 90


async def ensure_partners():
    """The first time the partner table is used it is filled with the printed card codes TH01 to TH30, active and without names."""
    db = C._db()
    if await db.ld_partners.count_documents({}) == 0:
        await db.ld_partners.insert_many([{"id": uid(), "code": f"TH{i:02d}", "name": "", "role": "", "phone": "", "upi_id": "", "active": True, "created_at": iso(now())} for i in range(1, 31)])


async def partner_by_code(code: str) -> Optional[dict]:
    code = (code or "").strip().upper()
    if not code:
        return None
    await ensure_partners()
    return await C._db().ld_partners.find_one({"code": code}, {"_id": 0})


async def group_uses(cid: Optional[str]) -> int:
    """Discounted orders this customer has had with WELCOME and partner codes together. Cancelled orders are not counted."""
    if not cid:
        return 0
    await ensure_partners()
    codes = [WELCOME] + [p["code"] async for p in C._db().ld_partners.find({}, {"_id": 0, "code": 1})]
    return await C._db().ld_coupon_uses.count_documents({"customer_id": cid, "status": "used", "code": {"$in": codes}})


async def code_ctx(cfg: dict, code: str, m10: str, cid: Optional[str]):
    """Everything the bill needs to know about a code: the config to quote with (a partner code is added as a copy of WELCOME), the partner, and the usage numbers."""
    code = (code or "").strip().upper()
    first = not (cid and await C._db().ld_orders.find_one({"customer_id": cid, "status": {"$ne": "cancelled"}}))
    if not code:
        return cfg, "", None, first, None
    partner = await partner_by_code(code)
    if partner:
        if not partner.get("active", True):
            raise HTTPException(400, "This code is not active")
        if m10 and "".join(ch for ch in partner.get("phone", "") if ch.isdigit())[-10:] == m10:
            raise HTTPException(400, "A partner cannot use their own code")
        base = dict(C.coupon_by_code(cfg, WELCOME) or {"type": "percent", "percent": 10})
        for k in ("usage_limit", "budget", "first_order_only", "starts_at", "expires_at", "note"):
            base.pop(k, None)
        spec = {**base, "code": code, "active": True, "public": False, "per_user_limit": PARTNER_ORDERS, "min_order": max(int(base.get("min_order") or 0), 10000)}
        cfg = {**cfg, "coupons": [*cfg["coupons"], spec]}
    stats = await C.coupon_stats(code, cid)
    if partner or code == WELCOME:
        stats["user_uses"] = await group_uses(cid)                 # one allowance for WELCOME and every partner code
    return cfg, code, partner, first, stats


async def _coupon_ctx(customer_id: Optional[str], code: str):
    """Kept for the public offers list: is this a first order, and how the code has been used."""
    first = not (customer_id and await C._db().ld_orders.find_one({"customer_id": customer_id, "status": {"$ne": "cancelled"}}))
    stats = await C.coupon_stats(code, customer_id) if (code or "").strip() else None
    return first, stats


async def create_order(b: PilotOrderIn, channel: str, actor: Optional[dict] = None, *, check_area: bool = True, account: Optional[dict] = None) -> dict:
    db = C._db()
    cfg = await get_config()
    m10 = mobile10(b.mobile)
    lat = lng = None
    if b.lat is not None or b.lng is not None:
        lat, lng = valid_point(b.lat, b.lng)
    if check_area and await pros_in(b.pincode, lat, lng) == 0:
        raise HTTPException(409, "We do not serve this pincode yet")
    slot = next((s for s in slots_for(cfg, b.speed) if s["date"] == b.slot_date and s["start"] == b.slot_start), None) if b.speed in C.ALL_SPEEDS else None
    if not slot or not slot.get("available", True):
        raise HTTPException(400, "That pickup time is no longer available. Pick another.")
    attr = {k: str(v)[:100] for k, v in list(b.attribution.items())[:8] if k in ATTR_KEYS and v}
    u = account or await guest_for(b.name, m10)                       # a signed-in customer's own account, else the guest record for this mobile
    qcfg, code, partner, first, stats = await code_ctx(cfg, b.code, m10, u["id"])
    q = C.priced(qcfg, b.service, b.services, b.speed, b.est_grams, first_order=first, code=code, cstats=stats)
    oid = uid()
    if q["coupon"]:                                                 # same limits as in the app: per-customer, total uses, budget, first order
        use_id = await O.redeem_coupon(qcfg, q, oid, {"id": u["id"], "name": b.name.strip(), "mobile": f"+91{m10}"})
        if (partner or code == WELCOME) and await group_uses(u["id"]) > PARTNER_ORDERS:      # two orders at the same moment cannot both take the last discounted order
            await db.ld_coupon_uses.delete_one({"id": use_id})
            raise HTTPException(400, "You have already used your discounted orders")
    ref = (u.get("referred_by") or {}).get("code") or (partner or {}).get("code", "")
    start = at_ist(datetime.fromisoformat(slot["date"]).date(), slot["start"])
    o = {"id": oid, "no": await next_order_no(), "customer_id": u["id"], "customer_name": b.name.strip(), "customer_mobile": f"+91{m10}", "pincode": b.pincode, "flat": b.flat.strip(),
         "address": b.address.strip(), "landmark": b.landmark.strip(), "lat": lat, "lng": lng, "service": q["service"], "services": [l["service"] for l in q["lines"]], "weigh_at_door": True, "speed": b.speed, "est_grams": q["est_grams"],
         "slot": {"date": slot["date"], "start": slot["start"], "end": slot["end"], "label": slot["label"]}, "pickup_at": iso(start), "deliver_by": slot["deliver_by"],
         "care_notes": b.care_notes.strip(), "coupon": q["coupon"], "quote": q, "paid": 0, "balance_due": q["payable"], "status": "booked", "pro_id": None, "pro_earning": 0,
         "photos": {}, "late_risk": False, "otp": f"{secrets.randbelow(9000) + 1000}", "tip": 0, "created_at": iso(now()), "updated_at": iso(now()),
         "source": "pilot", "channel": channel, "attribution": attr, "partner_code": (partner or {}).get("code", ""), "referred_by": ref, "new_customer": first, "track_token": secrets.token_urlsafe(16), "pilot_payments": []}
    await db.ld_orders.insert_one(dict(o))
    if partner:                                                     # the first partner code a mobile number is ever ordered with is kept, and never replaced
        await db.users.update_one({"id": u["id"], "referred_by": {"$exists": False}}, {"$set": {"referred_by": {"code": partner["code"], "at": iso(now())}}})
    who = {"role": "admin" if actor else "customer", "id": (actor or u)["id"], "name": (actor or {}).get("name", b.name)}
    await db.ld_order_events.insert_one({"id": uid(), "order_id": oid, "at": iso(now()), "from": "", "to": "booked", "actor_role": who["role"], "actor_id": who["id"], "actor_name": who["name"], "note": f"Pilot order ({channel})"})
    M.fire(f"New pilot order {o['no']}: {C.lines_text(q['lines'])}, Rs {q['payable'] // 100}", f"{b.name} {m10}\n{b.flat}, {b.address}, {b.pincode}\n{' + '.join(SERVICE_LABEL[x['service']] for x in q['lines'])}, {C.SPEED_LABEL[b.speed]}\nPickup: {slot['label']}\nSource: {attr.get('utm_source', 'direct')} {attr.get('utm_campaign', '')}\nPartner code: {(partner or {}).get('code') or '-'}{' (referred by ' + ref + ')' if ref and ref != (partner or {}).get('code') else ''}\nPayment is pending. Assign a Pro from Pilot in the admin.")
    return o


# ---------------------------------------------------------------- public: info, quote, order, tracking
@pilot_router.get("/info")
async def info():
    cfg = await get_config()
    return {"mode": cfg["pilot"].get("mode", "login"), "whatsapp_url": wa_link(cfg), "order_url": f"{cfg['pilot']['site_url'].rstrip('/')}/order", "apps": {"android_url": (cfg.get("apps") or {}).get("android_url", ""), "ios_url": (cfg.get("apps") or {}).get("ios_url", "")}}


@pilot_router.get("/offers")
async def offers():
    """The public offers that are running now, in words, for the website's FAQ."""
    cfg = await get_config()
    return [{"code": c["code"], "title": O._coupon_headline(c)} for c in cfg["coupons"] if c.get("public") and C.coupon_state(c, {"uses": 0, "user_uses": 0, "spent": 0}) == "active"]


@pilot_router.get("/rates")
async def rates():
    """Per kilo price including GST for each service and speed: the change in the payable amount for 10 more kilos, divided by 10 (so a flat fee is left out)."""
    cfg = await get_config()
    out = {}
    piece = {}
    for sp in C.speeds_of("iron_piece"):                    # ironing: the same sum, per piece
        a, b = (quote(cfg, "iron_piece", sp, n * C.PIECE_GRAMS, enforce_min=False)["payable"] for n in (50, 100))
        piece[sp] = round((b - a) / 50)
    for sv in SERVICES:
        if C.per_piece(sv):
            continue
        out[sv] = {}
        for sp in SPEEDS:
            a, b = quote(cfg, sv, sp, 10000, enforce_min=False)["payable"], quote(cfg, sv, sp, 20000, enforce_min=False)["payable"]
            out[sv][sp] = round((b - a) / 10)
    return {"per_kg": out, "per_piece": piece, "fee": quote(cfg, "wash_fold", "next_day", 10000, enforce_min=False).get("fee", 0)}


class PilotQuoteIn(BaseModel):
    service: str = ""
    services: list[str] = Field(default_factory=list, max_length=3)
    speed: str
    est_grams: int = Field(default=0, ge=0, le=60000)
    code: str = Field(default="", max_length=30)
    mobile: str = Field(default="", max_length=16)         # lets "first order only" and "once per customer" codes be checked before the order is placed


async def _known_customer(mobile: str) -> Optional[str]:
    d = "".join(ch for ch in (mobile or "") if ch.isdigit())[-10:]
    u = await C._db().users.find_one({"pilot_mobile": d}, {"_id": 0, "id": 1}) if len(d) == 10 else None
    return u["id"] if u else None


@pilot_router.post("/quote")
async def pilot_quote(b: PilotQuoteIn, request: Request):
    rate_limit(request, "pilot_quote", 60, 600)
    cfg = await get_config()
    m10 = "".join(ch for ch in (b.mobile or "") if ch.isdigit())[-10:]
    try:
        qcfg, code, _p, first, stats = await code_ctx(cfg, b.code, m10 if len(m10) == 10 else "", await _known_customer(b.mobile))
        return C.priced(qcfg, b.service, b.services, b.speed, b.est_grams, first_order=first, code=code, cstats=stats)
    except HTTPException as e:
        if not (b.code or "").strip() or e.status_code != 400 or "minimum order" in str(e.detail):
            raise
        return {**C.priced(cfg, b.service, b.services, b.speed, b.est_grams), "coupon_error": str(e.detail)}     # the bill without the code, and why it did not apply


@pilot_router.post("/coupons")
async def coupons(b: PilotQuoteIn, request: Request):
    """Public offers for the order being built: the ones that work now first, the others with the reason they do not."""
    rate_limit(request, "pilot_coupons", 60, 600)
    cfg = await get_config()
    cid = await _known_customer(b.mobile)
    first = not (cid and await C._db().ld_orders.find_one({"customer_id": cid, "status": {"$ne": "cancelled"}}))
    try:
        lines = C.priced(cfg, b.service, b.services, b.speed, b.est_grams, enforce_min=False)["lines"]
    except HTTPException:
        return []
    subtotal = sum(l["subtotal"] for l in lines)
    out = []
    for c in cfg["coupons"]:
        if not c.get("public"):
            continue
        stats = await C.coupon_stats(c["code"], cid)
        if c["code"].upper() == WELCOME:
            stats["user_uses"] = await group_uses(cid)
        if C.coupon_state(c, stats) != "active" or stats["user_uses"] >= int(c.get("per_user_limit") or 1) or (c.get("first_order_only") and not first):
            continue
        try:
            d, why = C.check_coupon(c, C.coupon_base(c, lines) or subtotal, lines[0]["service"], first, stats), ""
        except HTTPException as e:
            d, why = 0, str(e.detail)
        out.append({"code": c["code"], "title": O._coupon_headline(c), "note": c.get("note", ""), "eligible": not why, "saving": d, "reason": why})
    return sorted(out, key=lambda x: (not x["eligible"], -x["saving"]))



@pilot_router.post("/order")
async def place_order(b: PilotOrderIn, request: Request):
    rate_limit(request, "pilot_order", 8, 3600)
    me = await optional_user(request)
    o = await create_order(b, "app" if me else "link", account=me if me and me.get("role") == "customer" and not str(me.get("mobile", "")).startswith("pilot:") else None)
    cfg = await get_config()
    return {"id": o["id"], "no": o["no"], "token": o["track_token"], "payable": o["quote"]["payable"], "new_customer": o["new_customer"], **urls(cfg, o)}


def _timeline(o: dict) -> list:
    at = STAGE_AT.get(o["status"], 0)
    words = {"picked_up": "Clothes collected and counted", "washing": "Being ironed"} if C.per_piece(o["service"]) else {}
    return [{"key": k, "label": words.get(k, label), "done": i <= at and o["status"] != "cancelled"} for i, (k, label) in enumerate(STAGES)]


async def _by_token(token: str) -> dict:
    o = await C._db().ld_orders.find_one({"track_token": token, "source": "pilot"}, {"_id": 0}) if len(token or "") >= 16 else None
    if not o:
        raise HTTPException(404, "We could not find that order")
    return o


@pilot_router.get("/track/{token}")
async def track(token: str, request: Request):
    rate_limit(request, "pilot_track", 120, 600)
    o = await _by_token(token)
    cfg = await get_config()
    m = money(o)
    pro = await C._db().ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0, "name": 1}) if o.get("pro_id") else None
    link = pay_block(cfg, o)["upi_link"]
    q = o.get("final") or o["quote"]
    return {"pro_stage": pro_stage(o), "no": o["no"], "name": o["customer_name"].split()[0], "status": o["status"], "cancelled": o["status"] == "cancelled", "timeline": _timeline(o),
            "service": o["service"], "speed": o["speed"], "pickup": o["slot"]["label"], "deliver_by": o["deliver_by"], "pro_name": (pro or {}).get("name", "").split(" ")[0],
            "est_grams": o["est_grams"], "weighed_grams": o.get("final_grams"), "billed_grams": q.get("billable_grams"), "money": m,
            "pay_state": "refund" if m["refund_due"] else ("paid" if m["due"] == 0 and m["paid"] > 0 else ("pending" if o["status"] != "cancelled" else "none")),
            "upi_link": link, "qr_url": urls(cfg, o)["qr_url"] if link else "", "delivery_code": o["otp"] if o["status"] == "out_for_delivery" else "",
            "whatsapp_url": wa_link(cfg), "photo_scale": (o.get("photos") or {}).get("scale", ""),
            "invoice": {"subtotal": q["subtotal"], "fee": q.get("fee", 0), "gst": q.get("gst", 0), "payable": q["payable"]}}


@pilot_router.get("/track/{token}/qr.png")
async def qr_png(token: str, request: Request):
    rate_limit(request, "pilot_qr", 60, 600)
    o = await _by_token(token)
    cfg = await get_config()
    link = upi_link(cfg, o, money(o)["due"]) if o["status"] != "cancelled" else ""
    if not link:
        raise HTTPException(404, "Nothing to pay on this order")
    import segno
    buf = io.BytesIO()
    segno.make(link, error="m").save(buf, kind="png", scale=10, border=3)
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- admin
async def _row(o: dict, cfg: dict) -> dict:
    pro = await C._db().ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0, "name": 1}) if o.get("pro_id") else None
    m = money(o)
    q = o.get("final") or o["quote"]
    u = urls(cfg, o)
    return {"id": o["id"], "no": o["no"], "name": o["customer_name"], "mobile": o["customer_mobile"], "flat": o["flat"], "address": o["address"], "pincode": o["pincode"], "service": o["service"], "speed": o["speed"],
            "est_grams": o["est_grams"], "billed_grams": q.get("billable_grams"), "slot": o["slot"]["label"], "status": o["status"], "pro_name": (pro or {}).get("name", ""), "channel": o.get("channel", ""),
            "money": m, "payments": o.get("pilot_payments", []), "created_at": o["created_at"], "care_notes": o.get("care_notes", ""), "coupon": o.get("coupon", ""), "partner_code": o.get("partner_code", ""), "referred_by": o.get("referred_by", ""), "source_tag": (o.get("attribution") or {}).get("utm_campaign") or (o.get("attribution") or {}).get("utm_source") or "", "discount": (o.get("final") or o["quote"]).get("discount", 0), "has_pin": o.get("lat") is not None, "maps_url": maps_url(o.get("lat"), o.get("lng")), **u, "upi_link": upi_link(cfg, o, m["due"])}


@admin_pilot_router.get("/orders")
async def list_orders(code: str = "", admin: dict = Depends(admin_only)):
    cfg = await get_config()
    f: dict = {"source": "pilot"}
    if code.strip():
        c = code.strip().upper()
        f["$or"] = [{"partner_code": c}, {"referred_by": c}]
    rows = [await _row(o, cfg) async for o in C._db().ld_orders.find(f, {"_id": 0, "otp": 0}).sort("created_at", -1).limit(300)]
    return {"orders": rows, "pilot": cfg["pilot"], "whatsapp_url": wa_link(cfg), "order_url": f"{cfg['pilot']['site_url'].rstrip('/')}/order"}


@admin_pilot_router.post("/orders")
async def admin_create(b: PilotOrderIn, admin: dict = Depends(admin_only)):
    """An order taken over WhatsApp. The admin can override a pincode with no Pro yet; the order then waits for one."""
    o = await create_order(b, "whatsapp", admin, check_area=False)
    await audit(admin, "pilot_order", "ld_order", o["id"], {"mobile": o["customer_mobile"]})
    return await _row(o, await get_config())


class PayIn(BaseModel):
    kind: str = Field(pattern=r"^(payment|refund|undo)$")
    amount: int = Field(default=0, ge=0, le=5000000)
    ref: str = Field(default="", max_length=60)


@admin_pilot_router.post("/orders/{oid}/payment")
async def record_payment(oid: str, b: PayIn, admin: dict = Depends(admin_only)):
    """Put what happened outside the app into the books: money received on the QR, money sent back, or an undo of the last entry."""
    db = C._db()
    o = await db.ld_orders.find_one({"id": oid, "source": "pilot"}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Pilot order not found")
    acct, log, t = f"order_paid:{oid}", list(o.get("pilot_payments", [])), iso(now())
    paid = int(o.get("paid", 0))
    if b.kind == "payment":
        if b.amount <= 0:
            raise HTTPException(400, "Enter the amount received")
        await C.post("pilot_payment", oid, [("gateway", b.amount, 0), (acct, 0, b.amount)])
        paid += b.amount
        log.append({"id": uid(), "at": t, "by": admin.get("name", "admin"), "kind": "payment", "amount": b.amount, "ref": b.ref.strip(), "undone": False})
    elif b.kind == "refund":
        if b.amount <= 0 or b.amount > paid:
            raise HTTPException(400, "The refund cannot be more than what was received")
        await C.post("pilot_refund", oid, [(acct, b.amount, 0), ("gateway", 0, b.amount)])
        paid -= b.amount
        log.append({"id": uid(), "at": t, "by": admin.get("name", "admin"), "kind": "refund", "amount": b.amount, "ref": b.ref.strip(), "undone": False})
    else:
        last = next((e for e in reversed(log) if not e["undone"] and e["kind"] in ("payment", "refund")), None)
        if not last:
            raise HTTPException(409, "Nothing to undo")
        if last["kind"] == "payment":
            if last["amount"] > paid:
                raise HTTPException(409, "That payment was already refunded")
            await C.post("pilot_payment_undo", oid, [(acct, last["amount"], 0), ("gateway", 0, last["amount"])])
            paid -= last["amount"]
        else:
            await C.post("pilot_refund_undo", oid, [("gateway", last["amount"], 0), (acct, 0, last["amount"])])
            paid += last["amount"]
        last["undone"] = True
    o2 = {**o, "paid": paid}
    due = money(o2)["due"]
    await db.ld_orders.update_one({"id": oid}, {"$set": {"paid": paid, "pilot_payments": log, "balance_due": due, "updated_at": t}})
    await C.event(oid, "payment", {"role": "admin", "id": admin["id"], "name": admin.get("name", "admin")}, f"{b.kind} Rs {b.amount // 100}" if b.kind != "undo" else "Undid the last payment entry")
    await audit(admin, f"pilot_{b.kind}", "ld_order", oid, {"amount": b.amount, "ref": b.ref})
    return await _row({**o2, "pilot_payments": log, "balance_due": due}, await get_config())


# ---------------------------------------------------------------- partners: table, orders export, payout report
class PartnerIn(BaseModel):
    code: str = Field(default="", max_length=12)
    name: str = Field(default="", max_length=80)
    role: str = Field(default="", max_length=40)
    phone: str = Field(default="", max_length=16)
    upi_id: str = Field(default="", max_length=60)
    active: bool = True


def _clean_partner(b: PartnerIn) -> dict:
    phone = "".join(ch for ch in b.phone if ch.isdigit())[-10:] if b.phone.strip() else ""
    if b.phone.strip() and len(phone) != 10:
        raise HTTPException(400, "Enter the partner's 10 digit phone number")
    upi = b.upi_id.strip()
    if upi and not re.fullmatch(r"[\w.\-]{2,}@[A-Za-z0-9]{2,}", upi):
        raise HTTPException(400, "Enter a UPI ID such as name@okhdfcbank")
    return {"name": b.name.strip(), "role": b.role.strip(), "phone": phone, "upi_id": upi, "active": bool(b.active)}


@admin_pilot_router.get("/partners")
async def list_partners(admin: dict = Depends(admin_only)):
    await ensure_partners()
    db = C._db()
    rows = []
    async for p in db.ld_partners.find({}, {"_id": 0}).sort("code", 1):
        p["customers"] = await db.users.count_documents({"referred_by.code": p["code"]})
        p["orders"] = await db.ld_orders.count_documents({"partner_code": p["code"], "status": {"$ne": "cancelled"}})
        rows.append(p)
    return rows


@admin_pilot_router.post("/partners")
async def add_partner(b: PartnerIn, admin: dict = Depends(admin_only)):
    code = b.code.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,12}", code):
        raise HTTPException(400, "A code is 2 to 12 letters and numbers, for example TH31")
    if code == WELCOME or C.coupon_by_code(await get_config(), code):
        raise HTTPException(400, "That code is already a coupon")
    await ensure_partners()
    if await C._db().ld_partners.find_one({"code": code}):
        raise HTTPException(409, "That code already exists")
    p = {"id": uid(), "code": code, **_clean_partner(b), "created_at": iso(now())}
    await C._db().ld_partners.insert_one(dict(p))
    await audit(admin, "partner_add", "ld_partner", p["id"], {"code": code})
    return p


@admin_pilot_router.post("/partners/{code}")
async def edit_partner(code: str, b: PartnerIn, admin: dict = Depends(admin_only)):
    p = await partner_by_code(code)
    if not p:
        raise HTTPException(404, "Partner not found")
    sets = _clean_partner(b)                     # the code itself never changes: it is printed on cards and saved on customers
    await C._db().ld_partners.update_one({"code": p["code"]}, {"$set": sets})
    await audit(admin, "partner_edit", "ld_partner", p["id"], {"code": p["code"], **sets})
    return {**p, **sets}


def _day(s: str):
    try:
        return datetime.fromisoformat(s).date()
    except Exception:
        raise HTTPException(400, "Use dates like 2026-12-21")


def _csv(rows: list, header: list) -> str:
    import csv
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow(["'" + str(c) if isinstance(c, str) and c[:1] in "=+-@" else c for c in r])      # a cell that starts with = + - or @ would run as a formula in a spreadsheet
    return buf.getvalue()


def _ist_text(s: str) -> str:
    return ist(datetime.fromisoformat(s)).strftime("%Y-%m-%d %H:%M") if s else ""


@admin_pilot_router.get("/orders-csv")
async def orders_csv(code: str = "", start: str = "", end: str = "", admin: dict = Depends(admin_only)):
    f: dict = {"source": "pilot"}
    if code.strip():
        f["$or"] = [{"partner_code": code.strip().upper()}, {"referred_by": code.strip().upper()}]
    if start or end:
        f["created_at"] = {}
        if start:
            f["created_at"]["$gte"] = iso(at_ist(_day(start), "00:00"))
        if end:
            f["created_at"]["$lt"] = iso(at_ist(_day(end) + timedelta(days=1), "00:00"))
    head = ["Order", "Placed (IST)", "Customer", "Mobile", "Pincode", "Service", "Speed", "Status", "Est kg", "Billed kg", "Total Rs", "Discount Rs", "Received Rs", "Coupon or partner code", "Referred by", "Ad source", "Ad campaign", "Pieces (ironing)"]
    rows = []
    async for o in C._db().ld_orders.find(f, {"_id": 0}).sort("created_at", -1).limit(5000):
        q = o.get("final") or o["quote"]
        a = o.get("attribution") or {}
        rows.append([o["no"], _ist_text(o["created_at"]), o["customer_name"], o["customer_mobile"], o["pincode"], o["service"], o["speed"], o["status"], o["est_grams"] / 1000, (q.get("billable_grams") or 0) / 1000,
                     q["payable"] / 100, q.get("discount", 0) / 100, o.get("paid", 0) / 100, o.get("coupon", ""), o.get("referred_by", ""), a.get("utm_source", ""), a.get("utm_campaign", ""), q.get("pieces") or ""])
    return {"filename": f"pilot-orders{'-' + code.strip().upper() if code.strip() else ''}.csv", "csv": _csv(rows, head)}


COMPLETED = ("delivered", "closed", "claim_open")


async def _partner_report(start: str, end: str) -> list:
    """Per partner code: new customers, completed first orders and repeat orders in the dates, and what is owed. Only completed orders with the payment received count;
    a customer's first order is their earliest order that was not cancelled, and repeat orders are the ones placed within 90 days of it."""
    db = C._db()
    await ensure_partners()
    s_iso, e_iso = iso(at_ist(_day(start), "00:00")), iso(at_ist(_day(end) + timedelta(days=1), "00:00"))
    paid_orders = set()
    paid_total: dict = {}
    async for pay in db.ld_partner_payouts.find({}, {"_id": 0}):
        paid_orders.update(pay.get("order_ids", []))
        paid_total[pay["code"]] = paid_total.get(pay["code"], 0) + pay["amount"]
    out = {}
    async for p in db.ld_partners.find({}, {"_id": 0}).sort("code", 1):
        out[p["code"]] = {**p, "new_customers": 0, "completed_first": 0, "repeat": 0, "payout": 0, "payable_now": 0, "already_paid": paid_total.get(p["code"], 0), "orders": []}
    async for u in db.users.find({"referred_by.code": {"$in": list(out)}}, {"_id": 0, "id": 1, "referred_by": 1, "name": 1}):
        code = u["referred_by"]["code"]
        r = out[code]
        if s_iso <= u["referred_by"]["at"] < e_iso:
            r["new_customers"] += 1
        orders = [o async for o in db.ld_orders.find({"customer_id": u["id"], "status": {"$ne": "cancelled"}}, {"_id": 0}).sort("created_at", 1)]
        if not orders:
            continue
        first_at = datetime.fromisoformat(orders[0]["created_at"])
        for i, o in enumerate(orders):
            kind = "first" if i == 0 else ("repeat" if datetime.fromisoformat(o["created_at"]) <= first_at + timedelta(days=PARTNER_REPEAT_DAYS) else "")
            m = money(o)
            when = o.get("delivered_at") or o.get("updated_at", "")
            if not kind or o["status"] not in COMPLETED or not (m["paid"] > 0 and m["due"] == 0) or not (s_iso <= when < e_iso):
                continue
            amt = PARTNER_FIRST_PAISE if kind == "first" else PARTNER_REPEAT_PAISE
            done = o["id"] in paid_orders
            r["completed_first" if kind == "first" else "repeat"] += 1
            r["payout"] += amt
            r["payable_now"] += 0 if done else amt
            r["orders"].append({"id": o["id"], "no": o["no"], "customer": u.get("name", ""), "kind": kind, "amount": amt, "paid": done, "completed": _ist_text(when)})
    return [r for r in out.values() if r["new_customers"] or r["orders"]]


@admin_pilot_router.get("/partners-report")
async def partners_report(start: str, end: str, admin: dict = Depends(admin_only)):
    return {"start": start, "end": end, "rate": {"first": PARTNER_FIRST_PAISE, "repeat": PARTNER_REPEAT_PAISE, "repeat_days": PARTNER_REPEAT_DAYS}, "partners": await _partner_report(start, end)}


@admin_pilot_router.get("/partners-report-csv")
async def partners_report_csv(start: str, end: str, admin: dict = Depends(admin_only)):
    rows = [[r["code"], r["name"], r["role"], r["phone"], r["upi_id"], r["new_customers"], r["completed_first"], r["repeat"], r["payout"] / 100, r["already_paid"] / 100, r["payable_now"] / 100] for r in await _partner_report(start, end)]
    head = ["Code", "Partner", "Role", "Phone", "UPI ID", "New customers", "Completed first orders", "Completed repeat orders", "Payout Rs (all counted orders)", "Paid so far Rs (all time)", "To pay now Rs"]
    return {"filename": f"partner-payout-{start}-to-{end}.csv", "csv": _csv(rows, head)}


class PayoutIn(BaseModel):
    start: str
    end: str
    ref: str = Field(default="", max_length=60)


@admin_pilot_router.post("/partners/{code}/payout")
async def mark_paid(code: str, b: PayoutIn, admin: dict = Depends(admin_only)):
    """Record that a partner was paid for the orders still unpaid in these dates. Those orders are marked so they are never paid twice, even in an overlapping range."""
    row = next((r for r in await _partner_report(b.start, b.end) if r["code"] == code.strip().upper()), None)
    todo = [o for o in (row or {}).get("orders", []) if not o["paid"]]
    if not todo:
        raise HTTPException(409, "Nothing is left to pay for this partner in these dates")
    amount = sum(o["amount"] for o in todo)
    rec = {"id": uid(), "code": row["code"], "amount": amount, "start": b.start, "end": b.end, "paid_at": iso(now()), "by": admin.get("name", "admin"), "ref": b.ref.strip(),
           "order_ids": [o["id"] for o in todo], "first": sum(o["kind"] == "first" for o in todo), "repeat": sum(o["kind"] == "repeat" for o in todo)}
    await C._db().ld_partner_payouts.insert_one(dict(rec))
    await audit(admin, "partner_payout", "ld_partner", row["id"], {"code": row["code"], "amount": amount, "start": b.start, "end": b.end})
    return {k: v for k, v in rec.items() if k != "order_ids"}


@admin_pilot_router.get("/partners-payouts")
async def payouts(admin: dict = Depends(admin_only)):
    return [p async for p in C._db().ld_partner_payouts.find({}, {"_id": 0, "order_ids": 0}).sort("paid_at", -1).limit(200)]
