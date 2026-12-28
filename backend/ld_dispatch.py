"""Dispatch: who is offered a job, in what rounds, and when ops are told.

Eligible = active, online, not on holiday, same pincode (or inside the reach of a Pro with special access), service unlocked, capacity left.
Score = 0.5 level points + 0.2 nearness (same tower highest) + 0.2 on-time rate + 0.1 customer's past rating of her. A favourite goes first.
Round 1: the best one alone. Round 2: the next two. Round 3: everyone eligible in the pincode. Then ops are alerted. A Pro only gets jobs from her own pincode, unless admin gave her special access (see special_reaches).
First accept wins (see accept_offer).
"""
from datetime import timedelta
from fastapi import HTTPException

try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C


async def _load(order_id):
    return await C._db().ld_orders.find_one({"id": order_id}, {"_id": 0})


async def open_grams(pro_id: str) -> int:
    t = 0
    async for o in C._db().ld_orders.find({"pro_id": pro_id, "status": {"$in": list(ACTIVE_STATUSES)}}, {"_id": 0, "est_grams": 1}):
        t += o.get("est_grams", 0)
    return t


async def eligible(order: dict, cfg: dict, at, *, exclude=()) -> list:
    db = C._db()
    out = []
    async for p in db.ld_pros.find({"status": "active", "online": True, "$or": [{"pincode": order["pincode"]}, {"special.granted": True}]}, {"_id": 0}):
        if p["id"] in exclude:
            continue
        if p["pincode"] != order["pincode"] and not special_reaches(p, order["pincode"], order.get("lat"), order.get("lng")):
            continue
        hol = p.get("holiday_until")
        if hol and at.astimezone(IST).date().isoformat() <= hol:
            continue
        if order["service"] in ("wash_iron", *C.IRONING) and not p.get("unlock", {}).get("iron"):
            continue
        if order["speed"] in ("express", "tez") and not p.get("unlock", {}).get("express"):
            continue
        if await open_grams(p["id"]) + order["est_grams"] > p.get("capacity_grams", cfg["default_capacity_grams"]):
            continue
        out.append(p)
    return out


def distance_km(p: dict, order: dict):
    if None in (p.get("lat"), p.get("lng"), order.get("lat"), order.get("lng")):
        return None
    return haversine_km((p["lat"], p["lng"]), (order["lat"], order["lng"]))


async def score(p: dict, order: dict, cust: dict, cfg: dict) -> float:
    top = max(1, cfg["levels"][-1][1])
    level = min(1.0, max(0.0, p.get("points", 0) / top))
    km = distance_km(p, order)
    near = 0.5 if km is None else 1.0 if km <= 0.3 else 0.8 if km <= 1 else 0.6 if km <= 3 else 0.4
    ontime = (p.get("on_time_n", 0) / p["total_n"]) if p.get("total_n") else 0.8
    r = (cust or {}).get("ratings", {}).get(p["id"])
    past = (r / 5) if r else 0.6
    return round(0.5 * level + 0.2 * near + 0.2 * ontime + 0.1 * past, 4)


async def ranked(order: dict, cfg: dict, at, **kw) -> list:
    cust = await C._db().ld_customers.find_one({"user_id": order["customer_id"]}, {"_id": 0}) or {}
    pros = await eligible(order, cfg, at, **kw)
    scored = [(await score(p, order, cust, cfg), p) for p in pros]
    scored.sort(key=lambda x: -x[0])
    fav = cust.get("favourite_pro")
    scored.sort(key=lambda x: 0 if x[1]["id"] == fav else 1)       # stable: favourite first, rest by score
    return [p for _, p in scored]


async def raise_alert(kind: str, order_id: str, text: str, ref: str = ""):
    db = C._db()
    if await db.ld_alerts.find_one({"kind": kind, "order_id": order_id, "ref": ref, "open": True}):
        return
    await db.ld_alerts.insert_one({"id": uid(), "kind": kind, "order_id": order_id, "ref": ref, "text": text, "open": True, "at": iso(now())})


async def _offer(order: dict, pro: dict, rnd: int, cfg: dict, at):
    mins = cfg["offer_minutes"][order["speed"]]
    earn = pro_earning(cfg, order["service"], order["speed"], order["est_grams"])
    await C._db().ld_offers.insert_one({"id": uid(), "order_id": order["id"], "pro_id": pro["id"], "round": rnd, "status": "pending", "earning": earn,
                                         "created_at": iso(at), "expires_at": iso(at + timedelta(minutes=mins))})
    await notify(pro["user_id"], "booking_update", "New job offer", f"{'Iron' if order['service'] in C.IRONING else 'Wash'} {C.qty_text(order['service'], order['est_grams'])}{' in 120 minutes' if order['speed'] == 'tez' else ''} - you earn Rs {earn // 100}. Open to accept.", "/pro", dedupe=f"offer:{order['id']}:{pro['id']}", must_see=True)


async def advance(order_id: str, at=None) -> dict:
    """Run one dispatch step for an unassigned order. Safe to call any number of times: it only acts when a round is due."""
    at = at or now()
    db = C._db()
    cfg = await get_config()
    o = await _load(order_id)
    if not o or o["status"] != "booked":
        return {"action": "none"}
    if o.get("source") == "pilot":
        return {"action": "manual"}                 # pilot orders are assigned by the admin, never offered to Pros automatically
    if not o.get("dispatch") and parse(o["pickup_at"]) - at > timedelta(hours=cfg.get("dispatch_lead_hours", 24)):
        return {"action": "scheduled"}              # booked well ahead: Pros see it only shortly before pickup, so nobody takes a job weeks away and no alert fires early
    d = o.get("dispatch") or {"round": 0, "started": iso(at), "offered": [], "round_at": None}
    if d["round"] and d.get("round_at") and at < parse(d["round_at"]):
        # still waiting for this round; maybe alert ops
        pass
    else:
        await db.ld_offers.update_many({"order_id": order_id, "status": "pending"}, {"$set": {"status": "expired"}})
        rnd = d["round"] + 1
        if rnd == 4:
            await raise_alert("unaccepted", order_id, f"{o['no']}: nobody in {o['pincode']} accepted after all rounds", "final")
            d["round"] = 4
            await db.ld_orders.update_one({"id": order_id}, {"$set": {"dispatch": d}})
            return {"action": "alert"}
        if rnd > 4:
            return {"action": "none"}
        cands = await ranked(o, cfg, at, exclude=d["offered"])
        picks = cands[:1] if rnd == 1 else cands[:2] if rnd == 2 else cands
        if not picks:
            # nobody this round: don't burn the whole wait, move on at once
            d.update(round=rnd, round_at=iso(at))
            await db.ld_orders.update_one({"id": order_id}, {"$set": {"dispatch": d}})
            return await advance(order_id, at)
        for p in picks:
            await _offer(o, p, rnd, cfg, at)
        d["offered"] = d["offered"] + [p["id"] for p in picks]
        d["round"] = rnd
        d["round_at"] = iso(at + timedelta(minutes=cfg["offer_minutes"][o["speed"]]))
        d.setdefault("started", iso(at))
        await db.ld_orders.update_one({"id": order_id}, {"$set": {"dispatch": d}})
        await C.event(order_id, "dispatch", {"role": "system"}, f"Round {rnd}: offered to {len(picks)} Pro(s)")
    if at >= parse(d["started"]) + timedelta(minutes=cfg["alert_minutes"][o["speed"]]):
        await raise_alert("unaccepted", o["id"], f"{o['no']} not accepted after {cfg['alert_minutes'][o['speed']]} min", "time")
    return {"action": "round", "round": d["round"]}


async def accept_offer(offer_id: str, pro: dict, at=None) -> dict:
    """First accept wins: the order is claimed with a conditional update, so two Pros accepting together cannot both get it."""
    at = at or now()
    db = C._db()
    off = await db.ld_offers.find_one({"id": offer_id, "pro_id": pro["id"]}, {"_id": 0})
    if not off:
        raise HTTPException(404, "Offer not found")
    if off["status"] != "pending" or parse(off["expires_at"]) < at:
        raise HTTPException(409, "This job is no longer available")
    o = await _load(off["order_id"])
    if not o or o["status"] != "booked":
        await db.ld_offers.update_one({"id": offer_id}, {"$set": {"status": "expired"}})
        raise HTTPException(409, "Someone else took this job")
    res = await db.ld_orders.update_one({"id": o["id"], "status": "booked"}, {"$set": {"status": "assigned", "pro_id": pro["id"], "assigned_at": iso(at), "pro_earning": off["earning"], "updated_at": iso(at)}})
    if not res.matched_count:
        raise HTTPException(409, "Someone else took this job")
    await db.ld_offers.update_one({"id": offer_id}, {"$set": {"status": "accepted"}})
    await db.ld_offers.update_many({"order_id": o["id"], "status": "pending"}, {"$set": {"status": "expired"}})
    await db.ld_order_events.insert_one({"id": uid(), "order_id": o["id"], "at": iso(at), "from": "booked", "to": "assigned", "actor_role": "pro", "actor_id": pro["user_id"], "actor_name": pro["name"], "note": "Accepted"})
    await notify(o["customer_id"], "booking_update", "Your Laundry Pro is confirmed", f"{pro['name']} will collect your clothes.", f"/orders/{o['id']}", dedupe=f"assigned:{o['id']}")
    return await _load(o["id"])


async def release_job(order: dict, pro: dict, reason: str = "need help"):
    """Pro hands a job back (assigned only). Back to booked, her points drop, dispatch starts over without her."""
    cfg = await get_config()
    if order["status"] != "assigned" or order.get("pro_id") != pro["id"]:
        raise HTTPException(409, "You can only hand back a job before pickup")
    d = order.get("dispatch") or {}
    await move(order, "booked", {"role": "pro", "id": pro["user_id"], "name": pro["name"]}, reason,
               {"pro_id": None, "pro_earning": 0, "dispatch": {"round": 0, "started": iso(now()), "offered": [pro["id"]], "round_at": None}})
    await add_points(pro["id"], cfg["points"]["dropped"], "dropped")
    await advance(order["id"])


async def add_points(pro_id: str, delta: int, why: str):
    cfg = await get_config()
    db = C._db()
    p = await db.ld_pros.find_one_and_update({"id": pro_id}, {"$inc": {"points": delta}}, return_document=True)
    if p:
        pts = max(0, p["points"])
        ov = p.get("unlock_override") or {}
        await db.ld_pros.update_one({"id": pro_id}, {"$set": {"level": p.get("level_override") or level_for(pts, cfg),
                                                              "unlock": {"iron": bool(ov.get("iron")) or pts >= cfg["unlock"]["wash_iron_min_points"], "express": bool(ov.get("express")) or pts >= cfg["unlock"]["express_min_points"]}}})
        await db.ld_points.insert_one({"id": uid(), "pro_id": pro_id, "delta": delta, "why": why, "at": iso(now())})


async def dispatch_tick(at=None) -> int:
    """For the background loop: advance every unassigned order whose round is due."""
    at = at or now()
    n = 0
    async for o in C._db().ld_orders.find({"status": "booked"}, {"_id": 0, "id": 1}):
        await advance(o["id"], at)
        n += 1
    return n
