"""Home plan: compare what the household has with what the membership covers, and customise it.

Pricing comes only from the admin's rate card (service price / member price, member discount, per-frequency discount in
Admin > Memberships). Nothing here invents a price.

A customisation is stored as a standing `home_addons` block on the membership: the TARGET units per visit and frequency per service.
The extra cost is the target's value minus what the plan already covers. It is paid separately from the plan price (never charged blindly):
  * "renewal": saved now, editable any time, billed when the membership renews (the customer is notified and pays)
  * "now":     a prorated top-up for the rest of the current cycle, paid immediately
"""
from datetime import date, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.price_breakup import topup_breakup
except ModuleNotFoundError:
    from core import *  # noqa
    from price_breakup import topup_breakup

home_plan_router = APIRouter(prefix="/api/home-plan")

DEFAULT_FREQUENCIES = [{"key": "monthly", "label": "Once a month", "visits_per_month": 1, "discount_pct": 0},
                       {"key": "fortnightly", "label": "Every 2 weeks", "visits_per_month": 2, "discount_pct": 0},
                       {"key": "weekly", "label": "Every week", "visits_per_month": 4, "discount_pct": 0}]
UNIT_KINDS = (("bathroom", "bathrooms"), ("washroom", "bathrooms"), ("toilet", "bathrooms"), ("kitchen", "kitchens"),
              ("bedroom", "bedrooms"), ("room", "rooms"))


class AdjItem(BaseModel):
    service_id: str
    units: int = Field(ge=1, le=20)                 # target units per visit
    frequency: str = "monthly"                      # key from the rate card


class AdjustIn(BaseModel):
    items: List[AdjItem] = Field(max_length=12)
    when: str = Field(default="renewal", pattern="^(renewal|now)$")
    idempotency_key: Optional[str] = Field(default=None, min_length=8, max_length=128)


async def rate_card() -> dict:
    s = await get_settings()
    custom = s.get("custom_membership") or {}
    freqs = custom.get("frequencies") or DEFAULT_FREQUENCIES
    return {"frequencies": {f["key"]: {"visits_per_month": float(f["visits_per_month"]), "label": f.get("label") or f["key"],
                                       "discount_pct": float(f.get("discount_pct", 0))} for f in freqs},
            "member_discount_pct": float(custom.get("member_discount_pct", 10)),
            "min_unit_price": float(custom.get("min_unit_price", 285))}


def unit_kind(service: dict) -> Optional[str]:
    label = f"{service.get('unit_label') or ''} {service.get('name') or ''}".lower()
    for needle, kind in UNIT_KINDS:
        if needle in label:
            return kind
    return None


async def home_units(household_id: Optional[str]) -> dict:
    """What the home has on file. A kind that is not on file is simply absent."""
    if not household_id:
        return {}
    out = {}
    for kind, col in (("bathrooms", "home_bathrooms"), ("kitchens", "home_kitchens")):
        n = await db[col].count_documents({"household_id": household_id})
        if n:
            out[kind] = n
    rooms = await db.home_rooms.count_documents({"household_id": household_id})
    if rooms:
        out["rooms"] = rooms
        out["bedrooms"] = await db.home_rooms.count_documents({"household_id": household_id, "type": "bedroom"}) or None
    if "bathrooms" not in out:
        hh = await db.households.find_one({"id": household_id}, {"bathrooms": 1}) or {}
        if hh.get("bathrooms"):
            out["bathrooms"] = int(hh["bathrooms"])
    return {k: v for k, v in out.items() if v}


def unit_price(service: dict, card: dict, freq_key: str) -> float:
    """Price of one unit for one visit, ex-GST: member price if the admin set one, else the member discount; then the frequency discount."""
    base = service.get("member_price")
    if base in (None, "", 0):
        base = float(service["price"]) * (1 - card["member_discount_pct"] / 100)
    price = float(base) * (1 - card["frequencies"][freq_key]["discount_pct"] / 100)
    return max(price, unit_floor(service, float(card.get("min_unit_price") or 0)))


def unit_floor(service: dict, global_floor: float) -> float:
    """Lowest ex-GST price per unit-visit after discounts. A service can set its own (0 = none). The shared floor only guards services whose
    list price is above it, so a low-priced service (Home Reset at 129) keeps its member price."""
    own = service.get("min_unit_price")
    if own not in (None, ""):
        return float(own)
    return global_floor if float(service.get("price") or 0) > global_floor else 0.0


def pseudo_membership(ents: list) -> dict:
    """A membership-shaped dict for a pack the customer has not bought yet, so the same extras pricing works before and after joining."""
    return {"entitlements": [{"service_id": e["service_id"], "units_per_visit": int(e.get("units_per_visit", e.get("units", 1))),
                              "visits_per_month": float(e.get("visits_per_month", 1))} for e in ents],
            "end_date": (today_ist() + timedelta(days=29)).isoformat(), "plan_snapshot": {"duration_days": 30}}


async def quote_adjustment(m: dict, items: List[AdjItem], when: str = "renewal") -> dict:
    card = await rate_card()
    services = {s["id"]: s async for s in db.services.find({"active": True}, {"_id": 0})}
    cur = {e["service_id"]: e for e in (m.get("entitlements") or [])}
    lines, total_ex, total_gst, seen = [], 0.0, 0.0, set()
    remaining_days = max(1, (date.fromisoformat(m["end_date"]) - today_ist()).days + 1)
    period_days = int((m.get("plan_snapshot") or {}).get("duration_days") or 30)
    for it in items:
        s = services.get(it.service_id)
        if not s or it.service_id in seen:
            raise HTTPException(400, "One of the selected services is not available")
        if it.frequency not in card["frequencies"]:
            raise HTTPException(400, f"Choose a frequency for {s['name']}")
        if it.units > int(s.get("max_units") or 10):
            raise HTTPException(400, f"Maximum {s.get('max_units') or 10} {s.get('unit_label') or 'units'} for {s['name']}")
        seen.add(it.service_id)
        vpm = card["frequencies"][it.frequency]["visits_per_month"]
        e = cur.get(it.service_id) or {}
        cur_units, cur_vpm = int(e.get("units_per_visit", 0)), float(e.get("visits_per_month", 0))
        rate = unit_price(s, card, it.frequency)
        member_base = float(s["member_price"]) if s.get("member_price") not in (None, "", 0) else float(s["price"]) * (1 - card["member_discount_pct"] / 100)
        member_base = min(member_base, float(s["price"]))
        extra_unit_visits = max(0.0, it.units * vpm - cur_units * cur_vpm)    # unit-visits per month the plan does not cover
        monthly_ex = r2(rate * extra_unit_visits)
        list_ex = r2(float(s["price"]) * extra_unit_visits)                      # what the same visits cost at the normal price
        member_save = r2(max(0.0, (float(s["price"]) - member_base) * extra_unit_visits))
        freq_save = r2(max(0.0, list_ex - member_save - monthly_ex))             # the rest of the gap: the visit-frequency discount (and any floor effect)
        gst_rate = float(s.get("gst_rate") or 0)
        extra_visits_month = max(0.0, vpm - cur_vpm)   # more visits; a units-only upgrade lifts every visit instead
        lines.append({"service_id": s["id"], "name": s["name"], "unit_label": s.get("unit_label") or "unit", "target_units": it.units,
                      "frequency": it.frequency, "frequency_label": card["frequencies"][it.frequency]["label"], "visits_per_month": vpm,
                      "covered_units": cur_units, "covered_visits_per_month": cur_vpm, "rate_per_unit_visit": r2(rate),
                      "monthly_extra_ex_gst": monthly_ex, "list_monthly_ex_gst": list_ex, "member_saving_ex_gst": member_save,
                      "frequency_saving_ex_gst": freq_save, "frequency_discount_pct": card["frequencies"][it.frequency]["discount_pct"],
                      "member_discount_pct": r2((float(s["price"]) - member_base) / float(s["price"]) * 100) if float(s["price"]) else 0.0, "gst_rate": gst_rate, "extra_visits_per_month": extra_visits_month,
                      "already_covered": monthly_ex <= 0,
                      # display only: GST included
                      "monthly_extra_incl_gst": r2(monthly_ex * (1 + gst_rate / 100)), "list_monthly_incl_gst": r2(list_ex * (1 + gst_rate / 100)),
                      "rate_per_unit_visit_incl_gst": r2(rate * (1 + gst_rate / 100))})
        total_ex += monthly_ex
        total_gst += monthly_ex * gst_rate / 100
    monthly_total = r2(total_ex + total_gst)
    out = {"lines": lines, "monthly_ex_gst": r2(total_ex), "monthly_gst": r2(total_gst), "monthly_total": monthly_total, "when": when}
    if when == "now":
        frac = min(1.0, remaining_days / max(1, period_days))
        out.update({"due_today": r2(monthly_total * frac), "remaining_days": remaining_days,
                    "breakup": topup_breakup(lines, frac, r2(monthly_total * frac), remaining_days, period_days),
                    "note": f"Prorated for the {remaining_days} day(s) left in this cycle. Extra visits are added to this cycle."})
    else:
        out.update({"due_today": 0.0, "note": "Nothing is charged now. You'll be asked to pay this when your membership renews, and can change it any time before then."})
    return out


async def overview(user_id: str) -> dict:
    m = await active_membership(user_id)
    if not m:
        return {"membership": None}
    mv = await membership_view(m)
    units = await home_units(m.get("household_id"))
    services = {s["id"]: s async for s in db.services.find({"active": True}, {"_id": 0})}
    rows = []
    for e in mv["entitlements"]:
        s = services.get(e["service_id"]) or {}
        kind = unit_kind(s) if s else None
        have = units.get(kind) if kind else None
        covered = int(e.get("units_per_visit", 1))
        rows.append({"service_id": e["service_id"], "name": e.get("name") or s.get("name"), "unit_label": s.get("unit_label") or "unit",
                     "covered_units_per_visit": covered, "visits_per_month": e.get("visits_per_month"),
                     "visits_remaining": e["visits_remaining"], "home_units": have,
                     "gap": max(0, have - covered) if have is not None else None})
    card = await rate_card()
    addons = m.get("home_addons") or None
    return {"membership": {"id": m["id"], "plan_name": mv.get("plan_name"), "end_date": m["end_date"], "days_left": mv["days_left"],
                           "household_id": m.get("household_id")},
            "home_units": units, "coverage": rows, "home_addons": addons,
            "services": [{"id": s["id"], "name": s["name"], "unit_label": s.get("unit_label") or "unit", "max_units": int(s.get("max_units") or 10)}
                         for s in services.values()],
            "frequencies": [{"key": k, "label": v["label"], "visits_per_month": v["visits_per_month"], "discount_pct": v["discount_pct"]}
                            for k, v in card["frequencies"].items()]}


# ------------------------------------------------------------------ saving and paying
async def save_adjustment(user: dict, body: AdjustIn) -> dict:
    """Customise the plan. 'renewal' only saves it; 'now' returns a payment for the prorated top-up."""
    m = await active_membership(user["id"])
    if not m or m["status"] != "active":
        raise HTTPException(409, "You need an active membership to customise it")
    if not body.items:
        if body.when == "renewal":
            await db.memberships.update_one({"id": m["id"]}, {"$unset": {"home_addons": ""}, "$push": {"history": {"at": now_iso(), "event": "home customisation removed"}}})
            await audit(user, "home_addons_removed", "membership", m["id"])
            return {"saved": True, "removed": True}
        raise HTTPException(400, "Choose at least one service")
    q = await quote_adjustment(m, body.items, body.when)
    if body.when == "renewal":
        await db.memberships.update_one({"id": m["id"]}, {"$set": {"home_addons": {"items": [i.model_dump() for i in body.items], "updated_at": now_iso()}},
                                                         "$push": {"history": {"at": now_iso(), "event": "home customisation saved for next renewal"}}})
        await audit(user, "home_addons_saved", "membership", m["id"], {"monthly_total": q["monthly_total"]})
        return {"saved": True, "quote": q, "effective": "renewal"}
    if q["due_today"] <= 0:
        raise HTTPException(400, "Your plan already covers this, so there is nothing to add right now")
    if not body.idempotency_key:
        raise HTTPException(400, "idempotency_key is required")
    return await start_topup(user, m, body.items, q, body.idempotency_key, effective="now")


async def start_topup(user: dict, m: dict, items: List[AdjItem], q: dict, idem: str, *, effective: str) -> dict:
    try:
        from backend.server import checkout_payload, create_order
    except ModuleNotFoundError:
        from server import checkout_payload, create_order
    intent = {"membership_id": m["id"], "items": [i.model_dump() for i in items], "quote": q, "effective": effective}
    order = await create_order(user, "membership_addon", m["id"], q["due_today"], f"addon:{user['id']}:{idem}", "Home plan customisation")
    if order.get("intent") is None:
        await db.orders.update_one({"id": order["id"]}, {"$set": {"intent": intent}})
    return {"saved": False, "quote": q, "payment": checkout_payload(order, user), "effective": effective}


async def apply_addon_order(order: dict) -> dict:
    """Called after a VERIFIED payment of a membership_addon order. Idempotent."""
    intent = order.get("intent") or {}
    m = await db.memberships.find_one({"id": intent.get("membership_id"), "user_id": order["user_id"]}, {"_id": 0})
    if not m:
        raise HTTPException(404, "Membership not found")
    if order["id"] in (m.get("addon_order_ids") or []):
        return clean(m)
    q = intent["quote"]
    period_days = int((m.get("plan_snapshot") or {}).get("duration_days") or 30)
    cycle_days = period_days if intent.get("effective") == "renewal" else int(q.get("remaining_days") or period_days)
    frac = min(1.0, cycle_days / max(1, period_days))
    ents = [dict(e) for e in (m.get("entitlements") or [])]
    extra_total = 0
    for ln in q["lines"]:
        if ln["already_covered"]:
            continue
        add = max(1, int(round(ln["extra_visits_per_month"] * frac))) if ln["extra_visits_per_month"] > 0 else 0
        e = next((x for x in ents if x["service_id"] == ln["service_id"]), None)
        if e is None:
            e = {"service_id": ln["service_id"], "name": ln["name"], "unit_label": ln["unit_label"], "units_per_visit": ln["target_units"],
                 "visits_per_month": ln["visits_per_month"], "visits_total": 0}
            ents.append(e)
        e["visits_total"] = int(e["visits_total"]) + add
        e["units_per_visit"] = max(int(e.get("units_per_visit", 1)), ln["target_units"])
        e["visits_per_month"] = max(float(e.get("visits_per_month", 0)), ln["visits_per_month"])
        extra_total += add
    res = await db.memberships.update_one({"id": m["id"], "addon_order_ids": {"$ne": order["id"]}},
                                          {"$set": {"entitlements": ents}, "$inc": {"visits_total": extra_total},
                                           "$push": {"addon_order_ids": order["id"], "history": {"at": now_iso(), "event": f"customisation paid: +{extra_total} visit(s)"}}})
    if res.modified_count:
        await notify(order["user_id"], "membership", "Your home plan is updated", f"{extra_total} extra visit(s) were added to your membership.", "/my-home")
    return clean(await db.memberships.find_one({"id": m["id"]}))


async def on_membership_renewed(m: dict) -> None:
    """After each renewal: if the customer saved a customisation, ask them to pay for this cycle's extras. Never charges blindly."""
    addons = m.get("home_addons")
    if not addons or not addons.get("items"):
        return
    user = await db.users.find_one({"id": m["user_id"]}, {"_id": 0})
    if not user:
        return
    items = [AdjItem(**i) for i in addons["items"]]
    q = await quote_adjustment(m, items, "renewal")
    if q["monthly_total"] <= 0:
        return
    cycle = m["end_date"]
    idem = f"renew:{m['id']}:{cycle}"
    q["effective_note"] = "For this billing cycle"
    q["due_today"] = q["monthly_total"]
    q["remaining_days"] = int((m.get("plan_snapshot") or {}).get("duration_days") or 30)
    try:
        await start_topup(user, m, items, q, idem, effective="renewal")
    except Exception as e:  # payments not configured etc. The customer can still pay from My Home.
        logger.error(f"customisation payment could not be prepared for {m['id']}: {e}")
    await notify(m["user_id"], "membership", "Your customised plan is ready to pay",
                 f"Your extras for this cycle are {money_str(q['monthly_total'])}. Pay from My Home to add them.", "/my-home",
                 dedupe=f"home-addons:{m['id']}:{cycle}")


def money_str(x: float) -> str:
    return f"₹{x:,.0f}" if float(x).is_integer() else f"₹{x:,.2f}"


# ------------------------------------------------------------------ "cover my whole home" suggestion
async def suggestion(user_id: str) -> dict:
    """For the customer's home: what it costs to keep ALL their bathrooms/kitchens looked after, per frequency, priced by the membership engine
    (so the price floor and member rates apply). Works before and after buying a plan."""
    try:
        from backend.membership_engine import ConfigIn, ItemIn, custom_rules, quote_membership
    except ModuleNotFoundError:
        from membership_engine import ConfigIn, ItemIn, custom_rules, quote_membership
    rules = await custom_rules()
    hh = await db.households.find_one({"user_id": user_id, "archived": {"$ne": True}}, {"_id": 0}, sort=[("created_at", -1)])
    if not hh or not rules.get("enabled"):
        return {"suggestions": [], "default_frequency": None}
    units = await home_units(hh["id"])
    covered = {}
    m = await active_membership(user_id)
    for e in ((m or {}).get("entitlements") or []):
        covered[e["service_id"]] = int(e.get("units_per_visit", 1))
    plans = [] if m else await db.plans.find({"active": True, "archived": {"$ne": True}, "customizable": {"$ne": True}}, {"_id": 0}).sort("price", 1).to_list(20)
    default = rules.get("suggest_frequency") or "fortnightly"
    out = []
    async for s in db.services.find({"active": True}, {"_id": 0}).sort("sort", 1):
        kind = unit_kind(s)
        n = units.get(kind) if kind in ("bathrooms", "kitchens") else None
        if not n or (rules["service_ids"] and s["id"] not in rules["service_ids"]):
            continue
        n = min(int(n), int(s.get("max_units") or rules["max_units"]))
        # Not a member yet: the cheapest pack that already covers this service is the base; we price only the extra units on top of it.
        pack, in_pack = None, 0
        for p in plans:
            it = next((i for i in (p.get("items") or []) if i.get("service_id") == s["id"]), None)
            if it:
                pack, in_pack = p, int(it.get("units", 1))
                break
        have = covered.get(s["id"], in_pack if pack else 0)
        gap = n - have
        if gap <= 0:
            continue
        options = []
        base = m if m else (pseudo_membership([{"service_id": s["id"], "units": in_pack, "visits_per_month": next(
            (float(i.get("visits_per_month", 1)) for i in (pack.get("items") or []) if i.get("service_id") == s["id"]), 1.0)}]) if pack else None)
        for f in rules["frequencies"]:
            visits = float(f["visits_per_month"])
            try:
                if base is not None:      # priced exactly like the checkout and the Customise screen: target units x frequency minus what the pack covers
                    adj = await quote_adjustment(base, [AdjItem(service_id=s["id"], units=n, frequency=f["key"])], "renewal")
                    ln = adj["lines"][0]
                    ex, gst, tot, per = adj["monthly_ex_gst"], adj["monthly_gst"], adj["monthly_total"], ln["rate_per_unit_visit"]
                else:
                    q = await quote_membership(None, ConfigIn(items=[ItemIn(service_id=s["id"], units=gap, frequency=f["key"])], commitment_months=1, billing="monthly"))
                    ex, gst, tot, per = q["subtotal"], q["gst"], q["due_today"], r2(q["subtotal"] / max(1.0, gap * visits))
            except HTTPException:
                continue
            o = {"frequency": f["key"], "label": f["label"], "visits_per_month": visits, "monthly_ex_gst": ex, "gst": gst,
                 "monthly_total": tot, "per_unit_visit_ex_gst": per,
                 "per_unit_visit_incl_gst": r2(per * (1 + (float(s.get("gst_rate") or 0)) / 100))}
            if pack:
                g = float(pack.get("gst_rate", 18))
                pack_ex = r2(float(pack["price"]) / (1 + g / 100)) if pack.get("price_includes_gst") else float(pack["price"])
                o.update({"with_pack_ex_gst": r2(pack_ex + ex), "with_pack_total": r2((pack_ex + ex) * (1 + g / 100))})
            options.append(o)
        if options:
            out.append({"service_id": s["id"], "name": s["name"], "unit_label": s.get("unit_label") or "unit", "home_units": n, "covered_units": have,
                        "gap": gap, "pack": {"id": pack["id"], "name": pack["name"], "covers": in_pack} if pack else None, "options": options})
    return {"household_id": hh["id"], "has_membership": bool(m), "default_frequency": default, "suggestions": out}


# ------------------------------------------------------------------ routes
@home_plan_router.get("/suggestion")
async def get_suggestion(user: dict = Depends(current_user)):
    return await suggestion(user["id"])


@home_plan_router.get("")
async def get_overview(user: dict = Depends(current_user)):
    return await overview(user["id"])


@home_plan_router.post("/quote")
async def post_quote(body: AdjustIn, user: dict = Depends(current_user)):
    m = await active_membership(user["id"])
    if not m or m["status"] != "active":
        raise HTTPException(409, "You need an active membership to customise it")
    if not body.items:
        raise HTTPException(400, "Choose at least one service")
    return await quote_adjustment(m, body.items, body.when)


@home_plan_router.post("/adjust")
async def post_adjust(body: AdjustIn, user: dict = Depends(current_user)):
    return await save_adjustment(user, body)


@home_plan_router.get("/pay-pending")
async def pay_pending(user: dict = Depends(current_user)):
    """Re-open the unpaid customisation payment for this cycle, if there is one."""
    try:
        from backend.server import checkout_payload
    except ModuleNotFoundError:
        from server import checkout_payload
    m = await active_membership(user["id"])
    if not m:
        return {"payment": None}
    o = await db.orders.find_one({"user_id": user["id"], "kind": "membership_addon", "ref_id": m["id"], "status": {"$in": ["CREATED", "CREATING"]}},
                                 {"_id": 0}, sort=[("created_at", -1)])
    if not o or not o.get("razorpay_order_id"):
        return {"payment": None}
    q = (o.get("intent") or {}).get("quote") or {}
    return {"payment": checkout_payload(o, user), "amount": o["amount"], "quote": q}
