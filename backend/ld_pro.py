"""Laundry Pro side: sign-up, online switch, offers, the 7-step job, earnings and withdraw. Prefix /api/laundry/pro."""
import json
import re
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
    from backend import ld_dispatch as D
    from backend import ld_mail as M
    from backend.ld_orders import order_view, _clean
    from backend.auth_routes import session_response
    from backend.uploads import store_image
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C
    import ld_dispatch as D
    import ld_mail as M
    from ld_orders import order_view, _clean
    from auth_routes import session_response
    from uploads import store_image

pro_router = APIRouter(prefix="/api/laundry/pro")


class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mobile: str
    pin: str
    confirm_pin: str
    pincode: str
    flat: str = Field(min_length=1, max_length=40)
    address: str = Field(min_length=6, max_length=200)
    landmark: str = Field(default="", max_length=120)
    lat: float
    lng: float
    upi: str = Field(default="", max_length=80)
    accept_terms: bool = False


async def _legal_version() -> str:
    try:
        from ld_policies import legal_version
    except ModuleNotFoundError:
        from backend.ld_policies import legal_version
    return await legal_version()


KYC_DOCS = ("aadhaar_front", "aadhaar_back", "pan_front")


async def create_pro(body: SignupIn, docs: dict) -> dict:
    """Make the login and the Pro profile. `docs` maps aadhaar_front / aadhaar_back / pan_front to stored (private) image urls: all three are needed."""
    C.need_agreement(body.accept_terms)
    validate_pin(body.pin)
    if body.pin != body.confirm_pin:
        raise HTTPException(400, "PINs do not match")
    pin = valid_pincode(body.pincode)
    lat, lng = valid_point(body.lat, body.lng)
    missing = [k for k in KYC_DOCS if not docs.get(k)]
    if missing:
        raise HTTPException(400, "Add all three ID photos: Aadhaar front, Aadhaar back and PAN front")
    db = C._db()
    mobile = normalize_mobile(body.mobile)
    if await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "This mobile number already has an account. Sign in instead.")
    u = {"id": uid(), "name": body.name.strip(), "mobile": mobile, "email": None, "role": "pro", "status": "active", "pin_hash": hash_pin(body.pin), "session_version": 0, "source": "pro_signup", "created_at": now_iso(), "terms_accepted_at": now_iso(), "terms_version": await _legal_version()}
    await db.users.insert_one(dict(u))
    p = {"id": uid(), "user_id": u["id"], "name": u["name"], "mobile": mobile, "pincode": pin, "flat": body.flat.strip(), "address": body.address.strip(), "landmark": body.landmark.strip(), "lat": lat, "lng": lng,
         "upi": body.upi.strip(), "kyc": {**{k: docs[k] for k in KYC_DOCS}, "status": "submitted", "at": iso(now())}, "status": "applied", "online": False, "holiday_until": None, "points": 0, "level": "New",
         "unlock": {"iron": False, "express": False}, "capacity_grams": 0, "on_time_n": 0, "total_n": 0, "rating_sum": 0, "rating_n": 0, "created_at": iso(now())}
    await db.ld_pros.insert_one(dict(p))
    M.fire(f"New Laundry Pro registration: {u['name']}",
           f"A Laundry Pro has registered and is waiting for approval.\n\nName: {u['name']}\nMobile: {mobile}\nArea: {pin}, {p['flat']}, {p['address']}\nUPI: {p['upi'] or 'not given'}\nID photos: Aadhaar front and back, PAN front (open them in the admin dashboard)\n\nReview and approve: https://app.tezhelp.com/admin")
    return u


@pro_router.post("/signup")
async def signup(request: Request, name: str = Form(...), mobile: str = Form(...), pin: str = Form(...), confirm_pin: str = Form(...), pincode: str = Form(...), flat: str = Form(...),
                 address: str = Form(...), landmark: str = Form(""), lat: float = Form(...), lng: float = Form(...), upi: str = Form(""), accept_terms: bool = Form(False),
                 aadhaar_front: Optional[UploadFile] = File(None), aadhaar_back: Optional[UploadFile] = File(None), pan_front: Optional[UploadFile] = File(None)):
    """Multipart: the details plus three ID photos (taken with the camera or picked from the gallery). The photos are stored privately, only TezHelp admins can open them."""
    rate_limit(request, "ld_pro_signup", 10)
    body = SignupIn(name=name, mobile=mobile, pin=pin, confirm_pin=confirm_pin, pincode=pincode, flat=flat, address=address, landmark=landmark, lat=lat, lng=lng, upi=upi, accept_terms=accept_terms)
    C.need_agreement(accept_terms)
    files = {"aadhaar_front": aadhaar_front, "aadhaar_back": aadhaar_back, "pan_front": pan_front}
    if any(f is None or not f.filename for f in files.values()):
        raise HTTPException(400, "Add all three ID photos: Aadhaar front, Aadhaar back and PAN front")
    # check everything cheap first, so we never store ID photos for a sign-up that will be refused
    validate_pin(pin); valid_pincode(pincode); valid_point(lat, lng)
    if await C._db().users.find_one({"mobile": normalize_mobile(mobile)}):
        raise HTTPException(409, "This mobile number already has an account. Sign in instead.")
    docs = {k: (await store_image(f, {"id": "kyc"}, "photo", private=True))["id"] for k, f in files.items()}
    return session_response(await create_pro(body, docs))


async def pro_user(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "pro":
        raise HTTPException(403, "Laundry Pros only")
    p = await C._db().ld_pros.find_one({"user_id": user["id"]}, {"_id": 0})
    if not p:
        raise HTTPException(403, "No Pro profile")
    return p


async def active_pro(p: dict = Depends(pro_user)) -> dict:
    if p["status"] != "active":
        raise HTTPException(403, "Your account is waiting for TezHelp approval" if p["status"] == "applied" else "Your account is suspended. Call support.")
    return p


@pro_router.get("/me")
async def me(p: dict = Depends(pro_user)):
    cfg = await get_config()
    nxt = next((pt for n, pt in cfg["levels"] if pt > p.get("points", 0)), None)
    kyc = p.get("kyc") or {}
    return {**{k: v for k, v in p.items() if k != "kyc"}, "kyc_status": kyc.get("status", "missing"), "balance": await C.balance(f"pro_payable:{p['id']}"), "next_level_points": nxt,
            "rating": round(p["rating_sum"] / p["rating_n"], 1) if p.get("rating_n") else None, "min_withdraw": cfg["payout"]["min_withdraw"]}


class OnlineIn(BaseModel):
    online: bool


@pro_router.post("/online")
async def online(body: OnlineIn, p: dict = Depends(active_pro)):
    cfg = await get_config()
    await C._db().ld_pros.update_one({"id": p["id"]}, {"$set": {"online": body.online, "capacity_grams": p.get("capacity_grams") or cfg["default_capacity_grams"]}})
    return {"online": body.online}


class HolidayIn(BaseModel):
    until: Optional[str] = None      # YYYY-MM-DD, or null to come back


@pro_router.post("/holiday")
async def holiday(body: HolidayIn, p: dict = Depends(active_pro)):
    await C._db().ld_pros.update_one({"id": p["id"]}, {"$set": {"holiday_until": body.until, **({"online": False} if body.until else {})}})
    return {"holiday_until": body.until}


# ---------------------------------------------------------------- offers and jobs
@pro_router.get("/offers")
async def offers(p: dict = Depends(active_pro)):
    t = now()
    out = []
    async for off in C._db().ld_offers.find({"pro_id": p["id"], "status": "pending"}, {"_id": 0}):
        if parse(off["expires_at"]) < t:
            continue
        o = await C._db().ld_orders.find_one({"id": off["order_id"], "status": "booked"}, {"_id": 0})
        if not o:
            continue
        km = D.distance_km(p, o)
        out.append({"id": off["id"], "earning": off["earning"], "expires_at": off["expires_at"], "seconds_left": int((parse(off["expires_at"]) - t).total_seconds()), "service": o["service"], "speed": o["speed"],
                    "est_grams": o["est_grams"], "slot": o["slot"], "deliver_by": o["deliver_by"], "pincode": o["pincode"], "distance_km": round(km, 1) if km is not None else None})
    return out


@pro_router.post("/offers/{oid}/accept")
async def accept(oid: str, p: dict = Depends(active_pro)):
    return _job_view(await D.accept_offer(oid, p))


@pro_router.post("/offers/{oid}/decline")
async def decline(oid: str, p: dict = Depends(active_pro)):
    await C._db().ld_offers.update_one({"id": oid, "pro_id": p["id"], "status": "pending"}, {"$set": {"status": "declined"}})
    return {"ok": True}


def _job_view(o: dict) -> dict:
    """What a Pro may see: the address they need, the earning, the care notes. Never the customer's mobile (calls go through the masked number)."""
    keep = ("id", "no", "service", "speed", "est_grams", "final_grams", "billable_grams", "slot", "pickup_at", "deliver_by", "care_notes", "status", "pincode", "flat", "address", "landmark", "lat", "lng", "pro_earning", "photos", "steps", "late_risk", "customer_name", "tip", "balance_due")
    return {**{k: o.get(k) for k in keep}, "lines": C.order_lines(o), "weigh_at_door": bool(o.get("weigh_at_door")), "maps_url": maps_url(o.get("lat"), o.get("lng"))}


@pro_router.get("/jobs")
async def jobs(p: dict = Depends(active_pro)):
    rows = [_job_view(o) async for o in C._db().ld_orders.find({"pro_id": p["id"], "status": {"$in": list(ACTIVE_STATUSES)}}, {"_id": 0}).sort("pickup_at", 1)]
    return rows


@pro_router.get("/jobs/{jid}")
async def job(jid: str, p: dict = Depends(active_pro)):
    o = await C._db().ld_orders.find_one({"id": jid, "pro_id": p["id"]}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Job not found")
    cfg = await get_config()
    live = o["status"] in C.ACTIVE_STATUSES               # the customer's real number is shown only while the job is live
    phone = o.get("customer_mobile") or ""
    return {**_job_view(o), "customer_phone": phone if live and phone.startswith("+") else "", "masked_number": cfg["masked_number"], "support_phone": cfg["support_phone"], "events": [e async for e in C._db().ld_order_events.find({"order_id": jid}, {"_id": 0}).sort("at", 1)]}


@pro_router.get("/history")
async def history(p: dict = Depends(active_pro)):
    return [{**_job_view(o), "rating": o.get("rating"), "delivered_at": o.get("delivered_at")} async for o in C._db().ld_orders.find({"pro_id": p["id"], "status": {"$in": ["delivered", "closed", "claim_open"]}}, {"_id": 0}).sort("delivered_at", -1).limit(60)]


STEPS = ("start", "reached", "collect", "sort", "wash", "dry", "fold", "weigh", "out", "deliver")
# step -> (status it needs, status it leads to or None for a sub-step, needs a photo)
STEP_RULES = {"start": ("assigned", None), "reached": ("assigned", None), "collect": ("assigned", "picked_up"), "sort": ("picked_up", "washing"), "wash": ("washing", None), "dry": ("washing", None), "fold": ("washing", None),
              "weigh": ("washing", "ready"), "out": ("ready", "out_for_delivery"), "deliver": ("out_for_delivery", "delivered")}


async def weighed_lines(cfg: dict, cur: dict, pro: dict, grams: int, lines: Optional[list]) -> list:
    """What the Pro recorded at the door: the services in the bag and what each weighed (kilos for washing, counted pieces for ironing).
    One scale photo covers the whole washing load, so the weights of the washing services add up to what the scale showed.
    The Pro can change the services here (add one, drop one) and the bill follows. Without `lines`, the order's own service gets `grams`, as before."""
    if not lines:
        lines = [{"service": cur["service"], "grams": grams}]
    out, seen = [], set()
    for l in lines:
        sv, g = str((l or {}).get("service", "")), int((l or {}).get("grams", 0))
        if sv in seen:
            raise HTTPException(400, "Each service can only be listed once")
        seen.add(sv)
        if sv not in C.SERVICES and not (sv in C.RETIRED_SERVICES and sv == cur.get("service")):
            raise HTTPException(400, "Choose a service from the list")
        if g <= 0:
            continue                                            # a service with nothing in it is simply not part of the order
        if C.per_piece(sv):
            if g < C.PIECE_GRAMS or g % C.PIECE_GRAMS or g > cfg["max_grams"]:
                raise HTTPException(400, "Enter the number of pieces")
        elif g < 500 or g > cfg["max_grams"] * 2:
            raise HTTPException(400, "Enter the weight in kg")
        out.append({"service": sv, "grams": g})
    if not out:
        raise HTTPException(400, "Enter the weight in kg")
    if len(out) > 1 and cur["speed"] == "tez":
        raise HTTPException(400, "A Tez order is for ironing only")
    out.sort(key=lambda x: C.SVC_RANK.get(x["service"], 9))
    booked = {l["service"] for l in C.order_lines(cur)}
    if any(l["service"] in ("wash_iron", *C.IRONING) and l["service"] not in booked for l in out) and not (pro.get("unlock") or {}).get("iron"):
        raise HTTPException(403, "Ironing is not unlocked on your account yet, so you cannot add it at pickup")
    return out


async def go_back(o: dict, pro: dict, ceid: str, at) -> dict:
    """Back to step 1 after a mistake at pickup (wrong weight, wrong services, wrong photo). Allowed until washing starts. The weighing is cleared so the Pro does it again;
    what the customer paid stays as it is, and the new weight is settled against it (a refund if it is now less, a balance to pay if it is more)."""
    db = C._db()
    if ceid and await db.ld_client_events.find_one({"id": ceid}):
        return _job_view(await db.ld_orders.find_one({"id": o["id"]}, {"_id": 0}))
    cur = await db.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
    done = cur.get("steps") or {}
    if cur["status"] not in ("picked_up", "washing") or "collect" not in done or any(k in done for k in ("wash", "dry", "fold", "weigh")):
        raise HTTPException(409, "You can only go back to step 1 before washing starts")
    actor = {"role": "pro", "id": pro["user_id"], "name": pro["name"]}
    t = iso(at)
    await db.ld_orders.update_one({"id": cur["id"]}, {"$set": {"status": "assigned", "balance_due": 0, "pro_earning": 0, "updated_at": t},
                                                      "$unset": {"steps.collect": "", "steps.sort": "", "photos.bag": "", "photos.scale": "", "photos.stain": "", "final": "", "final_grams": "", "billable_grams": ""}})
    await db.ld_order_events.insert_one({"id": uid(), "order_id": cur["id"], "at": t, "from": cur["status"], "to": "assigned", "kind": "back", "actor_role": "pro", "actor_id": actor["id"], "actor_name": actor["name"], "note": "Pro went back to step 1 to redo the weighing"})
    if ceid:
        await db.ld_client_events.insert_one({"id": ceid, "order_id": cur["id"], "step": "back", "at": t})
    return _job_view(await db.ld_orders.find_one({"id": cur["id"]}, {"_id": 0}))


async def do_step(o: dict, pro: dict, step: str, *, grams: int = 0, photo: str = "", otp: str = "", ceid: str = "", at=None, lines: Optional[list] = None) -> dict:
    """One tap of the checklist. Idempotent on client_event_id so a flaky connection or an offline queue can resend safely."""
    at = at or now()
    db = C._db()
    if step not in STEP_RULES and step != "back":
        raise HTTPException(400, "Unknown step")
    if step == "back":
        return await go_back(o, pro, ceid, at)
    if ceid:
        prev = await db.ld_client_events.find_one({"id": ceid})
        if prev:
            return _job_view(await db.ld_orders.find_one({"id": o["id"]}, {"_id": 0}))
    need, to = STEP_RULES[step]
    cur = await db.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
    if cur["status"] != need:
        raise HTTPException(409, f"This step is not available now (job is {cur['status'].replace('_', ' ')})")
    actor = {"role": "pro", "id": pro["user_id"], "name": pro["name"]}
    cfg = await get_config()
    sets = {f"steps.{step}": iso(at)}
    weighed = False
    if step == "collect":
        # The Pro weighs the clothes at the customer's door, with a photo of the scale, and that weight is what is billed.
        wl = await weighed_lines(cfg, cur, pro, grams, lines)          # the services and what each weighed or counted, checked
        if not photo:
            raise HTTPException(400, "Take a photo of the clothes you counted" if C.ironing_only({"quote": {"lines": wl}, "service": wl[0]["service"]}) else "Take a photo of the clothes on the scale")
        if cur["speed"] == "tez":                               # the 120 minutes start when the clothes are collected
            sets["deliver_by"] = iso(at + timedelta(minutes=int(cfg["tez_minutes"])))
        sets["photos.bag"] = photo
        weighed = True
        grams = sum(l["grams"] for l in wl)
        sets["services"] = [l["service"] for l in wl]
        sets["service"] = wl[0]["service"]                       # the first of them stays the order's main service for everything that reads one
        cur = {**cur, "service": wl[0]["service"], "services": sets["services"]}
    elif step == "sort" and photo:
        sets["photos.stain"] = photo
    elif step in ("wash", "dry", "fold"):
        order_ = ("fold",) if C.ironing_only(cur) else ("wash", "dry", "fold")
        if step not in order_:
            raise HTTPException(409, "This order is only for ironing")
        for prior in order_[:order_.index(step)]:
            if prior not in (cur.get("steps") or {}):
                raise HTTPException(409, f"Finish '{prior}' first")
    elif step == "weigh":                                      # only for orders collected before weighing moved to the doorstep
        if cur.get("final_grams"):
            raise HTTPException(409, "This order was already weighed at pickup")
        if "fold" not in (cur.get("steps") or {}):
            raise HTTPException(409, "Finish folding or ironing first")
        if grams < 500 or grams > cfg["max_grams"] * 2:
            raise HTTPException(400, "Enter the weight in kg")
        if not photo:
            raise HTTPException(400, "Take a photo of the scale")
        weighed = True
    if weighed:
        sets.update({"photos.scale": photo, "final_grams": grams, "billable_grams": sum(l["billable_grams"] for l in C.quote_lines(cfg, wl if step == "collect" else [{"service": cur["service"], "grams": grams}], cur["speed"], enforce_min=False)["lines"])})
        base = cur["quote"]
        amb = None
        if base.get("ambassador"):                       # the free kilos are worked out again on the real weight, from what the month had left when this order was placed
            made = datetime.fromisoformat(cur["created_at"])
            amb = await C.ambassador_context(cur["customer_id"], cfg, made, exclude=cur["id"])
            if amb is None:                              # the programme was switched off or expired since: keep what the customer was promised at booking
                amb = {"free_left": {cur["service"]: base["ambassador"]["free_grams"]}, "rate": {cur["service"]: base["ambassador"]["rate"]}}
        items = wl if step == "collect" else [{"service": cur["service"], "grams": grams}]
        q = C.quote_lines(cfg, items, cur["speed"], enforce_min=False, amb=amb)
        cpn = coupon_by_code(cfg, base.get("coupon", ""))
        cbase = C.coupon_base(cpn, q["lines"]) if cpn else q["subtotal"]
        disc = q["discount"] if amb else min(base.get("discount", 0), cbase)
        if cpn and cpn.get("type") == "percent":          # a percentage follows the real weight; a budget-limited code never grows past what was reserved at booking
            disc = min(coupon_discount(cpn, cbase), base.get("discount", 0) if cpn.get("budget") else cbase)
        if base.get("coupon"):
            await C._db().ld_coupon_uses.update_many({"order_id": o["id"], "status": "used"}, {"$set": {"discount": disc}})
        fee = base.get("fee", 0)                                 # the Trust & Safety Fee the customer saw at booking does not change with weight
        taxable = q["subtotal"] - disc + fee
        gst_pct = base.get("gst_pct", q["gst_pct"])             # the GST rates the customer saw when booking
        svc_pct = base.get("gst_service_pct", q["gst_service_pct"])
        gp = gst_parts(q["subtotal"], disc, q["pro_share"], fee, gst_pct, svc_pct)
        gst = gp["gst"]
        final = {**q, "discount": disc, "coupon": base.get("coupon", ""), "fee": fee, "taxable": taxable, "gst_pct": gst_pct, "gst_service_pct": svc_pct, "gst_service": gp["gst_service"], "gst_platform": gp["gst_platform"], "gst": gst, "payable": taxable + gst, "est_grams": grams}
        sets["final"] = final
        sets["pro_earning"] = q["pro_share"]
        if grams > cur["est_grams"] * (1 + cfg["heavy_weight_alert_pct"] / 100):
            await D.raise_alert("heavy_weight", o["id"], f"{cur['no']}: {'counted' if C.per_piece(cur['service']) else 'weighed'} {C.qty_of({**cur, 'final': {'lines': wl if step == 'collect' else []}}, grams)} vs {C.qty_of(cur, cur['est_grams'])} estimate", "heavy")
            await notify(cur["customer_id"], "booking_update", "More clothes than you booked" if C.per_piece(cur["service"]) else "Your laundry weighed more", f"{cur['no']}: {C.qty_of({**cur, 'final': {'lines': wl if step == 'collect' else []}}, grams)} {'counted' if C.per_piece(cur['service']) else 'on the scale'} (you booked {C.qty_of(cur, cur['est_grams'])}). See the photo in the app.", f"/orders/{o['id']}", must_see=True)
    elif step in ("start", "reached"):                           # the Pro's way to the door; the status stays "assigned" until the clothes are collected
        if step in (cur.get("steps") or {}):
            raise HTTPException(409, "Already marked")
        if step == "start":
            sets["steps.start"] = iso(at)
        else:
            sets["steps.reached"] = iso(at)
            if "start" not in (cur.get("steps") or {}):
                sets["steps.start"] = iso(at)
    elif step == "out":
        if cur.get("balance_due", 0) > 0:
            raise HTTPException(409, f"Waiting for the customer to pay the extra Rs {cur['balance_due'] // 100}. We will tell you when it is done.")
    elif step == "deliver":
        if not photo and (not otp or otp != cur.get("otp")):
            raise HTTPException(400, "Take a photo at the door, or ask the customer for their 4-digit code")
        if photo:
            sets["photos.door"] = photo
    if step == "fold" and cur.get("final_grams"):                # weighed at pickup, so the clothes are ready to go out once folded
        to = "ready"
    if to:
        if step == "deliver":
            sets["delivered_at"] = iso(at)
        new = await move(cur, to, actor, step, sets)
    else:
        await db.ld_orders.update_one({"id": o["id"]}, {"$set": {**sets, "updated_at": iso(at)}})
        await C.event(o["id"], "step", actor, step)
        new = await db.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
    if ceid:
        await db.ld_client_events.insert_one({"id": ceid, "order_id": o["id"], "step": step, "at": iso(at)})
    if weighed:
        await settle_weighing(new, at)
    if step == "start":
        await notify(cur["customer_id"], "booking_update", "Your Laundry Pro is on the way", f"{pro['name']} has started for your pickup.", f"/orders/{o['id']}")
    if step == "reached":
        await notify(cur["customer_id"], "booking_update", "Your Laundry Pro has reached", f"{pro['name']} is at your door. Order {cur['no']}.", f"/orders/{o['id']}", must_see=True)
    if step == "collect":
        await notify(cur["customer_id"], "booking_update", "Clothes picked up", f"{pro['name']} has collected your clothes.", f"/orders/{o['id']}")
    if step == "out":
        await notify(cur["customer_id"], "booking_update", "On the way", f"Your clean clothes are out for delivery. Code to share at the door: {cur['otp']}", f"/orders/{o['id']}", must_see=True)
    if step == "deliver":
        await finish_delivery(new, pro, at)
        new = await db.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
    return _job_view(new)


async def settle_weighing(o: dict, at):
    """After the real weight is known: give back what was paid over, or ask for what is still due."""
    db = C._db()
    paid, final = o.get("paid", 0), o["final"]["payable"]
    cid = o["customer_id"]
    if o.get("source") == "pilot":                     # paid outside the app: the admin records what is received or given back
        await db.ld_orders.update_one({"id": o["id"]}, {"$set": {"balance_due": max(0, final - paid), "due_at": iso(at)}})
        return
    if paid > final:
        diff = paid - final
        await C.post("settle_refund", o["id"], [(f"order_paid:{o['id']}", diff, 0), (f"cust_credit:{cid}", 0, diff)])
        await db.ld_orders.update_one({"id": o["id"]}, {"$set": {"paid": final, "refunded": diff}})
        await notify(cid, "booking_update", "Money back in your wallet", f"{o['no']} {'had' if C.per_piece(o['service']) else 'weighed'} {C.qty_of(o, o['final_grams'])}. Rs {diff // 100} went back to your wallet.", f"/orders/{o['id']}", must_see=True)
    elif final > paid:
        due = final - paid
        await db.ld_orders.update_one({"id": o["id"]}, {"$set": {"balance_due": due, "due_at": iso(at)}})
        await notify(cid, "booking_update", "A little more to pay", f"{o['no']} {'had' if C.per_piece(o['service']) else 'weighed'} {C.qty_of(o, o['final_grams'])}. Please pay Rs {due // 100} more so we can deliver.", f"/orders/{o['id']}", must_see=True)


async def finish_delivery(o: dict, pro: dict, at):
    """Capture the real amount, credit the Pro, settle lateness, update her points and the referral."""
    db = C._db()
    cfg = await get_config()
    q = o.get("final") or o["quote"]
    cid, pid = o["customer_id"], pro["id"]
    cost = o.get("pro_earning", 0)
    paid = o.get("paid", 0)
    if o.get("source") == "pilot":
        paid = min(paid, q["payable"])                 # anything paid over stays in the order's account until the admin records the refund
    waived = max(0, q["payable"] - paid)          # an extra the customer never paid, waived by TezHelp: it is TezHelp's cost
    # what the customer paid for this order becomes TezHelp's sales; the Pro's share is set aside for her
    ents = [(f"order_paid:{o['id']}", paid, 0), ("marketing", q.get("discount", 0) + waived, 0), ("revenue", 0, q["subtotal"]), ("revenue", cost, 0), (f"pro_payable:{pid}", 0, cost)]
    if q.get("fee"):
        ents.append(("fee_revenue", 0, q["fee"]))                          # Trust & Safety Fee: all TezHelp's
    if q.get("gst"):
        ents.append(("gst_payable", 0, q["gst"]))                      # GST collected for the government: not TezHelp's money
    await C.post("delivery", o["id"], ents)
    late = parse(o["deliver_by"]) < at
    note = ""
    if late:
        if o["speed"] == "next_day":
            c = cfg["late_credit"]
            await C.post("late_credit", o["id"], [("marketing", c, 0), (f"cust_credit:{cid}", 0, c)])
            note = f"Late: Rs {c // 100} credit added"
        else:
            nd = kg_price(cfg, o["service"], "next_day")["customer"]
            prem = max(0, C.price_of(o["service"], o["billable_grams"], q["rate"] - nd))
            prem_gst = int(prem * (q.get("gst", 0) - gst_of(q.get("fee", 0), q.get("gst_pct", 0))) / max(1, q["subtotal"] - q.get("discount", 0)) + 0.5)   # the premium carries the same blended GST as the service part of the order
            if prem:
                await C.post("late_refund", o["id"], [("revenue", prem, 0), ("gst_payable", prem_gst, 0), (f"cust_credit:{cid}", 0, prem + prem_gst)] if prem_gst else [("revenue", prem, 0), (f"cust_credit:{cid}", 0, prem)])
            note = f"Late: {'Tez' if o['speed'] == 'tez' else 'express'} premium Rs {(prem + prem_gst) / 100:g} refunded"
        await notify(cid, "booking_update", "Sorry we were late", note, f"/orders/{o['id']}")
        await C.event(o["id"], "late", {"role": "system"}, note)
    await db.ld_pros.update_one({"id": pid}, {"$inc": {"total_n": 1, "on_time_n": 0 if late else 1}})
    await D.add_points(pid, cfg["points"]["late"] if late else cfg["points"]["on_time"], "late" if late else "on time")
    cust = await db.ld_customers.find_one({"user_id": cid}) or {}
    if cust.get("referred_by") and not cust.get("referral_paid"):
        amt = cfg["referral_credit"]
        for who in (cid, cust["referred_by"]):
            await C.post("referral", o["id"], [("marketing", amt, 0), (f"cust_credit:{who}", 0, amt)])
        await db.ld_customers.update_one({"user_id": cid}, {"$set": {"referral_paid": True}})
    await notify(cid, "booking_update", "Delivered", f"{o['no']} delivered. Rate your Pro.", f"/orders/{o['id']}", must_see=True)


@pro_router.post("/jobs/{jid}/step")
async def step(jid: str, step: str = Form(...), grams: int = Form(0), lines: str = Form(""), otp: str = Form(""), client_event_id: str = Form(""), photo: Optional[UploadFile] = File(None), p: dict = Depends(active_pro)):
    o = await C._db().ld_orders.find_one({"id": jid, "pro_id": p["id"]}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Job not found")
    url = ""
    if photo is not None and photo.filename:
        url = (await store_image(photo, {"id": p["user_id"]}, "photo"))["url"]
    parsed = None
    if lines.strip():
        try:
            parsed = json.loads(lines)
        except ValueError:
            raise HTTPException(400, "Could not read the services")
    return await do_step(o, p, step, grams=grams, photo=url, otp=otp, ceid=client_event_id, lines=parsed)


class HelpIn(BaseModel):
    kind: str = "need_help"      # need_help (hand the job back) | sos
    note: str = Field(default="", max_length=300)


@pro_router.post("/jobs/{jid}/help")
async def help_(jid: str, body: HelpIn, p: dict = Depends(active_pro)):
    o = await C._db().ld_orders.find_one({"id": jid, "pro_id": p["id"]}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Job not found")
    if body.kind == "sos":
        await D.raise_alert("sos", jid, f"SOS from {p['name']} on {o['no']}: {body.note}", p["id"])
        return {"ok": True}
    await D.release_job(o, p, body.note or "Pro needs help")
    return {"ok": True}


# ---------------------------------------------------------------- earnings
@pro_router.get("/earnings")
async def earnings(p: dict = Depends(active_pro)):
    db = C._db()
    t = ist(now()).date().isoformat()
    today = week = 0
    rows = []
    async for e in db.ld_ledger.find({"account": f"pro_payable:{p['id']}"}, {"_id": 0}).sort("at", -1).limit(200):
        d = ist(parse(e["at"])).date()
        amt = e["credit"] - e["debit"]
        if d.isoformat() == t and e["kind"] in ("delivery", "tip"):
            today += amt
        if (ist(now()).date() - d).days < 7 and e["kind"] in ("delivery", "tip"):
            week += amt
        rows.append({"at": e["at"], "kind": e["kind"], "amount": amt, "ref": e["ref"]})
    cfg = await get_config()
    bal, held = await C.balance(f"pro_payable:{p['id']}"), await requested_total(p["id"])
    payouts = [r async for r in db.ld_payouts.find({"pro_id": p["id"]}, {"_id": 0}).sort("requested_at", -1).limit(10)]
    return {"balance": bal, "requested": held, "available": bal - held, "today": today, "week": week, "rows": rows[:50], "min_withdraw": cfg["payout"]["min_withdraw"], "payouts": payouts}


UPI_RE = re.compile(r"^[A-Za-z0-9._\-]{2,64}@[A-Za-z][A-Za-z0-9]{1,31}$")


async def requested_total(pro_id: str) -> int:
    """Money the Pro has already asked to be paid and TezHelp has not paid yet."""
    return sum([r["amount"] async for r in C._db().ld_payouts.find({"pro_id": pro_id, "status": "requested"}, {"_id": 0, "amount": 1})])


class WithdrawIn(BaseModel):
    amount: int = Field(ge=100)


@pro_router.post("/withdraw")
async def withdraw(body: WithdrawIn, p: dict = Depends(active_pro)):
    """Asks TezHelp to pay money to the Pro's UPI ID. TezHelp pays by hand and marks the request paid; the balance only drops then."""
    cfg = await get_config()
    upi = (p.get("upi") or "").strip()
    if not upi:
        raise HTTPException(400, "Add your UPI ID first")
    if not UPI_RE.match(upi):
        raise HTTPException(400, "Your UPI ID does not look right. Check it in Me.")
    if body.amount < cfg["payout"]["min_withdraw"]:
        raise HTTPException(400, f"Minimum payout is Rs {cfg['payout']['min_withdraw'] // 100}")
    bal = await C.balance(f"pro_payable:{p['id']}")
    held = await requested_total(p["id"])
    if body.amount > bal - held:
        raise HTTPException(400, "That is more than your available balance")
    db = C._db()
    n = await db.ld_payouts.count_documents({"pro_id": p["id"], "requested_at": {"$gte": iso(at_ist(ist(now()).date(), "00:00"))}, "status": {"$ne": "rejected"}})
    if n >= cfg["payout"]["withdraws_per_day"]:
        raise HTTPException(429, f"You can ask for a payout up to {cfg['payout']['withdraws_per_day']} times a day")
    await db.ld_payouts.insert_one({"id": uid(), "pro_id": p["id"], "amount": body.amount, "upi": upi, "status": "requested", "requested_at": iso(now())})
    return {"ok": True, "balance": bal, "requested": held + body.amount, "available": bal - held - body.amount}


class SpecialIn(BaseModel):
    all_gurgaon: bool = False
    radius_km: float = Field(default=0, ge=0, le=60)


@pro_router.put("/special")
async def set_special(body: SpecialIn, p: dict = Depends(active_pro)):
    """A Pro with special access chooses how far she will go: every job in Gurugram, or a radius around her home pin."""
    s = p.get("special") or {}
    if not s.get("granted"):
        raise HTTPException(403, "Special access has not been given to you")
    if body.radius_km > s.get("max_km", 15):
        raise HTTPException(400, f"The most TezHelp allows you is {s.get('max_km', 15)} km")
    if body.radius_km > 0 and p.get("lat") is None:
        raise HTTPException(400, "Your home location is not saved. Call TezHelp support.")
    await C._db().ld_pros.update_one({"id": p["id"]}, {"$set": {"special.all_gurgaon": body.all_gurgaon, "special.radius_km": round(body.radius_km, 1)}})
    return {"ok": True}


class ProfileIn(BaseModel):
    upi: str = Field(max_length=80)


@pro_router.put("/profile")
async def profile(body: ProfileIn, p: dict = Depends(pro_user)):
    await C._db().ld_pros.update_one({"id": p["id"]}, {"$set": {"upi": body.upi.strip()}})
    return {"ok": True}
