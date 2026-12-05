"""Membership pricing engine (predefined + custom plans), checkout and activation. Backend is the source of truth."""
from datetime import date, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.price_breakup import membership_breakup
except ModuleNotFoundError:
    from core import *  # noqa
    from price_breakup import membership_breakup

membership_router = APIRouter(prefix="/api")

DEFAULT_CUSTOM = {
    "enabled": True,
    "service_ids": [],  # empty = every active service
    "frequencies": [{"key": "monthly", "label": "Once a month", "visits_per_month": 1},
                    {"key": "fortnightly", "label": "Every 2 weeks", "visits_per_month": 2},
                    {"key": "weekly", "label": "Every week", "visits_per_month": 4}],
    "commitments": [{"months": 1, "label": "1 month", "discount_pct": 0},
                    {"months": 3, "label": "3 months", "discount_pct": 5},
                    {"months": 6, "label": "6 months", "discount_pct": 7}],
    "billing": ["monthly", "upfront"],
    "upfront_extra_discount_pct": 3,
    "member_discount_pct": 10,
    "max_units": 6,
    "min_unit_price": 285,  # floor per unit-visit (ex-GST) after all discounts; protects margin on recurring routes
    "products": [],  # [{"id","name","description","price_per_month"}]
    "complimentary": [{"name": "Kitchen Care", "description": "Complimentary kitchen care", "min_monthly_value": 600}],
    "terms": "Custom memberships are billed per the billing structure you choose. Visits are valid within each billing period and do not carry over. Cancel anytime before the next billing date; committed discounts apply only to completed commitments.",
}


async def custom_rules() -> dict:
    s = await get_settings()
    return {**DEFAULT_CUSTOM, **(s.get("custom_membership") or {})}


class ItemIn(BaseModel):
    service_id: str
    units: int = Field(default=1, ge=1, le=20)
    frequency: str = "monthly"


class ConfigIn(BaseModel):
    items: List[ItemIn] = []
    commitment_months: int = 1
    billing: str = "monthly"
    product_ids: List[str] = []


class MQuoteIn(BaseModel):
    plan_id: Optional[str] = None
    config: Optional[ConfigIn] = None
    extras: List[ItemIn] = Field(default_factory=list, max_length=6)   # fit a fixed plan to the home: target units x frequency per service


def _period(months: int, billing: str) -> tuple[int, int]:
    """(period_months, period_days): monthly billing renews every month; upfront covers the whole commitment."""
    pm = 1 if billing == "monthly" else months
    return pm, 30 * pm


async def quote_membership(plan_id: str | None, config: ConfigIn | None, extras: List[ItemIn] | None = None) -> dict:
    rules = await custom_rules()
    plan = await db.plans.find_one({"id": plan_id, "active": True, "archived": {"$ne": True}}, {"_id": 0}) if plan_id else None
    if plan_id and not plan:
        raise HTTPException(404, "This plan is not available")
    if not plan and not rules["enabled"]:
        raise HTTPException(400, "Custom memberships are not available right now")
    services = {s["id"]: s async for s in db.services.find({"active": True}, {"_id": 0})}
    freqs = {f["key"]: f for f in (plan.get("frequencies") if plan and plan.get("frequencies") else rules["frequencies"])}
    lines, ents = [], []

    if plan and (not plan.get("customizable") or not config):
        # Fixed predefined plan: admin price per billing period, entitlements from plan items.
        months = int(plan.get("commitment_months") or 1)
        billing = plan.get("billing") or "monthly"
        pm, days = _period(months, billing)
        items = plan.get("items") or [{"service_id": i, "units": 1, "visits_per_month": int(plan.get("visits_per_cycle", 1))}
                                      for i in plan.get("included_service_ids", [])]
        for it in items:
            s = services.get(it["service_id"])
            if s:
                ents.append({"service_id": s["id"], "name": s["name"], "unit_label": s.get("unit_label") or "unit",
                             "units_per_visit": int(it.get("units", 1)), "visits_per_month": float(it.get("visits_per_month", 1)),
                             "visits_total": int(round(float(it.get("visits_per_month", 1)) * pm))})
        base = r2(plan["price"] * pm)
        if plan.get("price_includes_gst"):  # e.g. "₹99/month" all-inclusive
            base = r2(base / (1 + float(plan.get("gst_rate", 18)) / 100))
        lines.append({"name": f"{plan['name']} ({pm} month{'s' if pm > 1 else ''})", "amount": base})
        applied, extra_ex = [], 0.0
        if extras:     # extra units / a higher frequency, priced like the Customise screen, bought and collected together with the plan
            try:
                from backend.home_plan import AdjItem, pseudo_membership, quote_adjustment
            except ModuleNotFoundError:
                from home_plan import AdjItem, pseudo_membership, quote_adjustment
            adj = await quote_adjustment(pseudo_membership(ents), [AdjItem(**x.model_dump()) for x in extras], "renewal")
            for ln, x in zip(adj["lines"], extras):
                if ln["already_covered"]:
                    continue
                amt = r2(ln["monthly_extra_ex_gst"] * pm)
                ms, fs = r2(ln["member_saving_ex_gst"] * pm), r2(ln["frequency_saving_ex_gst"] * pm)
                lines.append({"name": f"For your home: {ln['name']} · {ln['target_units']} {str(ln['unit_label']).removeprefix('per ')}(s) · {ln['frequency_label']}", "amount": amt,
                              "member_saving": ms, "frequency_saving": fs, "member_pct": ln["member_discount_pct"], "frequency_pct": ln["frequency_discount_pct"]})
                e = next((e for e in ents if e["service_id"] == ln["service_id"]), None)
                if e is None:
                    e = {"service_id": ln["service_id"], "name": ln["name"], "unit_label": ln["unit_label"], "units_per_visit": 1, "visits_per_month": 0.0, "visits_total": 0}
                    ents.append(e)
                e["units_per_visit"] = max(int(e["units_per_visit"]), ln["target_units"])
                e["visits_per_month"] = max(float(e["visits_per_month"]), ln["visits_per_month"])
                e["visits_total"] = int(round(e["visits_per_month"] * pm))
                extra_ex += amt
                applied.append(x.model_dump())
            base = r2(base + extra_ex)
            if applied and not float(plan["price"]) and not (plan.get("items") or plan.get("included_service_ids")):
                lines.pop(0)    # a "build your own" plan has no base price: the customer's own choices ARE the plan price
        sub, value = base, sum(services[e["service_id"]]["price"] * e["units_per_visit"] * e["visits_per_month"] for e in ents if e["service_id"] in services)
        gst_rate = float(plan.get("gst_rate", 18))
        products = plan.get("products") or []
        complimentary = plan.get("complimentary") or []
        terms = plan.get("terms", "")
        period_price = plan["price"]
        if applied:   # keep the plan's own price basis (GST-inclusive or not) and add the extras per billing month
            period_price = r2(plan["price"] + extra_ex / pm * ((1 + gst_rate / 100) if plan.get("price_includes_gst") else 1))
        discount, parts, capped_note = 0.0, [], ""
    else:
        if not config or not config.items:
            raise HTTPException(400, "Choose at least one service")
        allowed = set(rules["service_ids"] or services.keys()) if not plan else set(services.keys())
        commits = {int(c["months"]): c for c in (plan.get("commitments") if plan and plan.get("commitments") else rules["commitments"])}
        if config.commitment_months not in commits:
            raise HTTPException(400, "Choose an available commitment")
        if config.billing not in (plan.get("billing_options") if plan and plan.get("billing_options") else rules["billing"]):
            raise HTTPException(400, "Choose an available billing option")
        months, billing = config.commitment_months, config.billing
        pm, days = _period(months, billing)
        seen, value = set(), 0.0
        try:
            from backend.home_plan import unit_floor
        except ModuleNotFoundError:
            from home_plan import unit_floor
        floor, max_pct = float(rules.get("min_unit_price") or 0), 100.0
        for it in config.items:
            s = services.get(it.service_id)
            if not s or it.service_id not in allowed or it.service_id in seen:
                raise HTTPException(400, "One of the selected services is not available for memberships")
            if it.frequency not in freqs:
                raise HTTPException(400, f"Choose a frequency for {s['name']}")
            if it.units > int(s.get("max_units") or rules["max_units"]):
                raise HTTPException(400, f"Maximum {s.get('max_units') or rules['max_units']} {s.get('unit_label') or 'units'} for {s['name']}")
            seen.add(it.service_id)
            sf = unit_floor(s, floor)
            if sf and s["price"] > 0:
                max_pct = min(max_pct, max(0.0, (1 - sf / s["price"]) * 100))
            vpm = float(freqs[it.frequency]["visits_per_month"])
            monthly = s["price"] * it.units * vpm
            value += monthly
            lines.append({"name": f"{s['name']} · {it.units} {s.get('unit_label') or 'unit'}(s) · {freqs[it.frequency]['label']}", "amount": r2(monthly * pm)})
            ents.append({"service_id": s["id"], "name": s["name"], "unit_label": s.get("unit_label") or "unit", "units_per_visit": it.units,
                         "frequency": it.frequency, "frequency_label": freqs[it.frequency]["label"], "visits_per_month": vpm,
                         "visits_total": int(round(vpm * pm))})
        catalog = {p["id"]: p for p in (plan.get("products") if plan else rules["products"]) or []}
        products = []
        for pid in config.product_ids:
            p = catalog.get(pid)
            if not p:
                raise HTTPException(400, "Selected product is not available")
            products.append(p)
            lines.append({"name": f"{p['name']} (product)", "amount": r2(float(p.get("price_per_month", 0)) * pm)})
        gross = r2(sum(l["amount"] for l in lines))
        pct = float(rules["member_discount_pct"]) + float(commits[months].get("discount_pct", 0)) + \
            (float(rules["upfront_extra_discount_pct"]) if billing == "upfront" and months > 1 else 0) + float((plan or {}).get("discount_pct", 0))
        eff = min(pct, 60, max_pct)
        discount = r2(gross * eff / 100)
        parts = [("Member discount", float(rules["member_discount_pct"]), "Taken off every TezHelp membership"),
                 (f"{months}-month commitment", float(commits[months].get("discount_pct", 0)), f"For committing to {months} month(s)"),
                 ("Paying upfront", float(rules["upfront_extra_discount_pct"]) if billing == "upfront" and months > 1 else 0.0, "For paying the whole commitment in one go"),
                 ("Plan offer", float((plan or {}).get("discount_pct", 0)), "A discount that comes with this plan")]
        capped_note = f"Your discounts add up to {pct:g}%, but they are limited to {eff:g}% for the services you chose." if eff < pct - 0.001 else ""
        sub = r2(gross - discount)
        period_price = r2(sub / pm)
        gst_rate = float((plan or {}).get("gst_rate", 18))
        complimentary = (plan.get("complimentary") if plan else None) or \
            [c for c in rules["complimentary"] if value >= float(c.get("min_monthly_value", 0))]
        terms = (plan or {}).get("terms") or rules["terms"]
    gst = r2(sub * gst_rate / 100)
    due = r2(sub + gst)
    for ln in lines:        # display only: each line as the customer sees it, GST included
        ln["amount_incl_gst"] = r2(ln["amount"] * (1 + gst_rate / 100))
    future = r2(due * (months // pm - 1)) if billing == "monthly" and months > 1 else 0.0
    one_time_value = r2(sum(services[e["service_id"]]["price"] * e["units_per_visit"] * e["visits_total"] for e in ents if e["service_id"] in services) * (1 + gst_rate / 100))
    out = {"plan_id": plan["id"] if plan else None, "name": plan["name"] if plan else "Custom household membership",
            "custom": not plan or bool(config and plan.get("customizable")), "lines": lines, "discount": discount, "subtotal": sub,
            "gst_rate": gst_rate, "gst": gst, "due_today": due, "future_payments": future,
            "future_note": f"then {money_str(due)} every month for {months - 1} more month(s)" if future else "",
            "commitment_months": months, "billing": billing, "period_days": days, "entitlements": ents,
            "complimentary": complimentary, "products": products, "terms": terms, "period_price": period_price,
            "savings": max(0.0, r2(one_time_value - due)),
            "config": config.model_dump() if config else None, "extras": applied if not (not plan or (config and plan.get("customizable"))) else []}
    out["extras_savings"] = r2(sum(l.get("member_saving", 0) + l.get("frequency_saving", 0) for l in lines))
    out["breakup"] = membership_breakup(out, plan, parts, capped_note)
    return out


def pretty_date(iso: str) -> str:
    try:
        d = date.fromisoformat(str(iso)[:10])
        return f"{d.day} {d.strftime('%b %Y')}"
    except ValueError:
        return str(iso)


def money_str(x: float) -> str:
    return f"₹{x:,.0f}" if float(x).is_integer() else f"₹{x:,.2f}"


@membership_router.get("/memberships/builder")
async def builder_options():
    rules = await custom_rules()
    svc = await db.services.find({"active": True}, {"_id": 0}).sort("sort", 1).to_list(100)
    ids = set(rules["service_ids"] or [s["id"] for s in svc])
    return {**{k: rules[k] for k in ("enabled", "frequencies", "commitments", "billing", "products", "complimentary", "terms", "max_units", "member_discount_pct", "upfront_extra_discount_pct")},
            "services": [{k: s.get(k) for k in ("id", "name", "description", "category", "price", "unit_label", "image_url", "min_units", "max_units")} for s in svc if s["id"] in ids]}


@membership_router.post("/memberships/quote")
async def membership_quote(body: MQuoteIn):
    return await quote_membership(body.plan_id, body.config, body.extras)


class CheckoutAddress(BaseModel):
    name: str = Field(default="", max_length=60)
    flat: str = Field(default="", max_length=60)
    society: str = Field(default="", max_length=120)
    address: str = Field(default="", max_length=240)
    locality: str = Field(default="", max_length=120)
    city: str = Field(default="Gurugram", max_length=60)
    pincode: str = Field(default="", max_length=10)
    bathrooms: int = Field(default=1, ge=1, le=10)


class PurchaseIn(MQuoteIn):
    household_id: Optional[str] = None
    address: Optional[CheckoutAddress] = None
    idempotency_key: str = Field(min_length=8, max_length=128)


@membership_router.post("/memberships/purchase")
async def purchase_membership(body: PurchaseIn, user: dict = Depends(current_user)):
    try:
        from backend.server import checkout_payload, create_order
    except ModuleNotFoundError:
        from server import checkout_payload, create_order
    q_hh = {"user_id": user["id"], "archived": {"$ne": True}} | ({"id": body.household_id} if body.household_id else {})
    hh = await db.households.find_one(q_hh)
    if body.household_id and not hh:
        raise HTTPException(404, "Household not found")
    hh = hh or {"id": None}
    current = await active_membership(user["id"])
    renewal = False
    if current:
        same = (body.plan_id and current.get("plan_id") == body.plan_id) or (not body.plan_id and not current.get("plan_id"))
        if not same:
            raise HTTPException(409, "You already have an active membership. Contact support to change plans.")
        if (date.fromisoformat(current["end_date"]) - today_ist()).days > 7:
            raise HTTPException(409, "Renewal opens 7 days before your membership ends.")
        renewal = True
        if (current.get("autopay") or {}).get("status") == "active":
            raise HTTPException(409, "Autopay renews this membership automatically. Cancel autopay first to renew manually.")
        if current.get("config") and not body.config:
            body.config = ConfigIn(**current["config"])
        if current.get("extras") and not body.extras:      # a renewal keeps what the customer fitted to their home
            body.extras = [ItemIn(**x) for x in current["extras"]]
    q = await quote_membership(body.plan_id, body.config, body.extras)
    if not q["entitlements"]:
        raise HTTPException(400, "Choose at least one service for your plan")
    intent = {"plan_id": q["plan_id"], "household_id": hh["id"], "renewal": renewal, "membership_id": current["id"] if current else None, "quote": q,
              "address": body.address.model_dump() if body.address else None}
    if q["due_today"] <= 0:
        return {"membership": await activate_membership(user["id"], intent, None, "app"), "payment": None}
    if autopay_wanted(q) and not renewal:
        return {"membership": None, "payment": await start_autopay(user, intent, body.idempotency_key), "summary": q}
    order = await create_order(user, "membership", q["plan_id"] or "custom", q["due_today"], f"membership:{user['id']}:{body.idempotency_key}",
                               f"{q['name']}{' renewal' if renewal else ''}")
    if order.get("intent") is None:
        await db.orders.update_one({"id": order["id"]}, {"$set": {"intent": intent}})
    return {"membership": None, "payment": checkout_payload(order, user), "summary": q}


async def note_renewal_for_rollover(m: dict, added: dict) -> None:
    """Remember what this renewal added, so unused visits from the period that just ended can be settled when it ends."""
    try:
        from backend.membership_rollover import record_renewal
    except ModuleNotFoundError:
        from membership_rollover import record_renewal
    await record_renewal(m, added)


async def activate_membership(user_id: str, intent: dict, order_id: str | None, source: str) -> dict:
    q = intent["quote"]
    if order_id:
        done = await db.memberships.find_one({"$or": [{"activation_order_id": order_id}, {"renewal_order_ids": order_id}]}, {"_id": 0})
        if done:
            return done
    visits = sum(e["visits_total"] for e in q["entitlements"])
    if intent.get("renewal") and intent.get("membership_id"):
        m = await db.memberships.find_one({"id": intent["membership_id"]}, {"_id": 0})
        new_end = (date.fromisoformat(m["end_date"]) + timedelta(days=q["period_days"])).isoformat()
        ents = [{**e, "visits_total": e["visits_total"] + next((n["visits_total"] for n in q["entitlements"] if n["service_id"] == e["service_id"]), 0)}
                for e in m.get("entitlements", [])]
        res = await db.memberships.update_one(
            {"id": m["id"], "renewal_order_ids": {"$ne": order_id}},
            {"$set": {"end_date": new_end, "status": "active", "entitlements": ents}, "$inc": {"visits_total": visits, "renewals": 1},
             "$push": {"renewal_order_ids": order_id, "history": {"at": now_iso(), "event": f"renewed until {new_end}"}}})
        if res.modified_count:
            await note_renewal_for_rollover(m, {n["service_id"]: n["visits_total"] for n in q["entitlements"]})
            await notify(user_id, "membership", "Membership renewed", f"{q['name']} is renewed until {new_end}.", "/(tabs)/membership")
            try:
                try:
                    from backend.home_plan import on_membership_renewed
                except ModuleNotFoundError:
                    from home_plan import on_membership_renewed
                await on_membership_renewed(await db.memberships.find_one({"id": m["id"]}, {"_id": 0}))
            except Exception as e:  # never undo a verified renewal
                logger.error(f"customisation billing failed for {m['id']}: {e}")
        return clean(await db.memberships.find_one({"id": m["id"]}))
    start = today_ist()
    plan = await db.plans.find_one({"id": q["plan_id"]}, {"_id": 0}) if q["plan_id"] else {}
    m = {"id": uid(), "user_id": user_id, "household_id": intent["household_id"], "plan_id": q["plan_id"],
         "plan_snapshot": {"name": q["name"], "description": (plan or {}).get("description", ""), "price": q["period_price"], "gst_rate": q["gst_rate"],
                           "duration_days": q["period_days"], "visits_per_cycle": visits, "included_service_ids": [e["service_id"] for e in q["entitlements"]],
                           "complimentary": q["complimentary"], "benefits": (plan or {}).get("benefits", []), "products": q["products"], "terms": q["terms"],
                           "renewal_rule": (plan or {}).get("renewal_rule", "Renew from the Membership tab up to 7 days before it ends."),
                           "commitment_months": q["commitment_months"], "billing": q["billing"], "rollover_cap": int((plan or {}).get("rollover_cap") or 0),
                           "cancel_cutoff_hours": (plan or {}).get("cancel_cutoff_hours", 4), "reschedule_cutoff_hours": (plan or {}).get("reschedule_cutoff_hours", 4),
                           "household_bound": (plan or {}).get("household_bound", True), "home": (plan or {}).get("home")},
         "entitlements": q["entitlements"], "config": q.get("config"), "extras": q.get("extras") or [], "commitment_end": (start + timedelta(days=30 * q["commitment_months"] - 1)).isoformat(),
         "status": "active", "start_date": start.isoformat(), "end_date": (start + timedelta(days=q["period_days"] - 1)).isoformat(),
         "visits_total": visits, "visits_used_offset": 0, "renewals": 0, "renewal_order_ids": [], "source": source,
         "concierge_enabled": True, "history": [{"at": now_iso(), "event": "activated"}], "created_at": now_iso()}
    if order_id:
        m["activation_order_id"] = order_id
    try:
        await db.memberships.insert_one(m)
    except Exception:
        return clean(await db.memberships.find_one({"activation_order_id": order_id}))
    m.pop("_id", None)
    try:    # household mapping + home profile; must never undo a verified payment
        try:
            from backend.home_engine import on_membership_activated
        except ModuleNotFoundError:
            from home_engine import on_membership_activated
        m = await on_membership_activated(m, intent.get("address"))
    except Exception as e:
        logger.error(f"home engine link failed for membership {m['id']}: {e}")
    await notify(user_id, "membership", "Welcome to your membership",
                 f"{q['name']} is active until {pretty_date(m['end_date'])}. Tez, your personal concierge, is now available.", "/(tabs)/membership")
    await audit({"id": user_id}, "membership_activated", "membership", m["id"], {"source": source, "custom": q["custom"]})
    return m


# ================================================================== AUTOPAY (Razorpay Subscriptions)
# Monthly-billed memberships are collected with a Razorpay mandate (UPI Autopay / card / eMandate).
# Razorpay runs the schedule; each verified charge extends the membership by one billing period.
import hashlib as _hashlib
import hmac as _hmac
from starlette.concurrency import run_in_threadpool as _thread

AUTOPAY_OPEN_ENDED_CYCLES = 60  # 1-month commitment renews monthly until the customer cancels


def autopay_wanted(q: dict) -> bool:
    return q["billing"] == "monthly" and q["due_today"] > 0


async def rzp_plan_id(rz, paise: int, name: str) -> str:
    cached = await db.rzp_plans.find_one({"amount_paise": paise})
    if cached:
        return cached["razorpay_plan_id"]
    p = await _thread(rz.plan.create, {"period": "monthly", "interval": 1,
                                        "item": {"name": "TezHelp membership", "amount": paise, "currency": "INR", "description": name[:200]}})
    await db.rzp_plans.update_one({"amount_paise": paise}, {"$setOnInsert": {"amount_paise": paise, "razorpay_plan_id": p["id"]}}, upsert=True)
    return (await db.rzp_plans.find_one({"amount_paise": paise}))["razorpay_plan_id"]


async def start_autopay(user: dict, intent: dict, idem: str) -> dict:
    q = intent["quote"]
    key = f"autopay:{user['id']}:{idem}"
    sub = await db.subscriptions.find_one({"idempotency_key": key}, {"_id": 0})
    if not sub:
        rz = razorpay_client()
        paise = int(round(q["due_today"] * 100))
        try:
            plan_id = await rzp_plan_id(rz, paise, q["name"])
            months = int(q["commitment_months"])
            r = await _thread(rz.subscription.create, {"plan_id": plan_id, "total_count": months if months > 1 else AUTOPAY_OPEN_ENDED_CYCLES,
                                                         "quantity": 1, "customer_notify": 1,
                                                         "notes": {"user_id": user["id"], "kind": "membership"}})
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"razorpay subscription failed: {e}")
            raise HTTPException(502, "Could not start autopay. Please try again.")
        sub = {"id": uid(), "idempotency_key": key, "user_id": user["id"], "razorpay_subscription_id": r["id"], "razorpay_plan_id": plan_id,
               "amount": q["due_today"], "amount_paise": paise, "intent": intent, "status": "created", "charged_ids": [],
               "membership_id": None, "created_at": now_iso()}
        await db.subscriptions.insert_one(dict(sub))
    kid, _ = razorpay_keys()
    return {"key_id": kid, "subscription_id": sub["razorpay_subscription_id"], "amount": sub["amount_paise"], "currency": "INR",
            "description": f"{q['name']} · monthly autopay",
            "prefill": {"name": user.get("name"), "contact": user.get("mobile"), "email": user.get("email") or ""}}


async def record_autopay_charge(sub: dict, payment_id: str) -> dict:
    """Idempotent: each Razorpay payment id activates (first) or renews (later) exactly once."""
    claimed = await db.subscriptions.update_one({"id": sub["id"], "charged_ids": {"$ne": payment_id}},
                                                {"$push": {"charged_ids": payment_id}, "$set": {"status": "active", "last_charged_at": now_iso()}})
    sub = await db.subscriptions.find_one({"id": sub["id"]}, {"_id": 0})
    if not claimed.modified_count:
        return clean(await db.memberships.find_one({"id": sub.get("membership_id")})) if sub.get("membership_id") else None
    if not sub.get("membership_id"):
        other = await active_membership(sub["user_id"])
        if other:  # customer bought another membership meanwhile: extend it instead of creating a second one
            await db.subscriptions.update_one({"id": sub["id"]}, {"$set": {"membership_id": other["id"]}})
            sub["membership_id"] = other["id"]
    if not sub.get("membership_id"):
        m = await activate_membership(sub["user_id"], {**sub["intent"], "renewal": False}, payment_id, "autopay")
        await db.subscriptions.update_one({"id": sub["id"]}, {"$set": {"membership_id": m["id"]}})
    else:
        m = await activate_membership(sub["user_id"], {**sub["intent"], "renewal": True, "membership_id": sub["membership_id"]}, payment_id, "autopay")
    await db.memberships.update_one({"id": m["id"]}, {"$set": {"autopay": {"subscription_id": sub["razorpay_subscription_id"], "status": "active",
                                                                          "amount": sub["amount"], "last_payment_id": payment_id}}})
    await db.payments_log.insert_one({"id": uid(), "user_id": sub["user_id"], "kind": "autopay", "subscription_id": sub["razorpay_subscription_id"],
                                      "razorpay_payment_id": payment_id, "amount": sub["amount"], "at": now_iso()})
    return clean(await db.memberships.find_one({"id": m["id"]}))


class AutopayVerifyIn(BaseModel):
    razorpay_payment_id: str = Field(min_length=6, max_length=64)
    razorpay_subscription_id: str = Field(min_length=6, max_length=64)
    razorpay_signature: str = Field(min_length=16, max_length=256)


@membership_router.post("/memberships/autopay/verify")
async def verify_autopay(body: AutopayVerifyIn, user: dict = Depends(current_user)):
    sub = await db.subscriptions.find_one({"razorpay_subscription_id": body.razorpay_subscription_id, "user_id": user["id"]}, {"_id": 0})
    if not sub:
        raise HTTPException(404, "Autopay not found")
    _, secret = razorpay_keys()
    expected = _hmac.new(secret.encode(), f"{body.razorpay_payment_id}|{sub['razorpay_subscription_id']}".encode(), _hashlib.sha256).hexdigest()
    if not _hmac.compare_digest(expected, body.razorpay_signature):
        raise HTTPException(400, "We could not verify this autopay. If money was deducted it will be reconciled automatically.")
    m = await record_autopay_charge(sub, body.razorpay_payment_id)
    return {"kind": "membership", "membership": m}


@membership_router.post("/memberships/autopay/cancel")
async def cancel_autopay(user: dict = Depends(current_user)):
    m = await active_membership(user["id"])
    sid = ((m or {}).get("autopay") or {}).get("subscription_id")
    if not sid or m["autopay"].get("status") not in ("active", "halted"):
        raise HTTPException(404, "No active autopay")
    try:
        await _thread(razorpay_client().subscription.cancel, sid, {"cancel_at_cycle_end": 0})
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"autopay cancel failed: {e}")
        raise HTTPException(502, "Could not cancel autopay right now. Please try again.")
    await db.subscriptions.update_one({"razorpay_subscription_id": sid}, {"$set": {"status": "cancelled"}})
    await db.memberships.update_one({"id": m["id"]}, {"$set": {"autopay.status": "cancelled"},
                                                      "$push": {"history": {"at": now_iso(), "event": "autopay cancelled by customer"}}})
    await notify(user["id"], "membership", "Autopay cancelled", f"Your membership stays active until {pretty_date(m['end_date'])}. Renew anytime from the Membership tab.", "/(tabs)/membership")
    return {"ok": True}


async def handle_subscription_event(event: dict) -> None:
    kind = event.get("event", "")
    payload = event.get("payload", {})
    s = (payload.get("subscription") or {}).get("entity") or {}
    sub = await db.subscriptions.find_one({"razorpay_subscription_id": s.get("id")}, {"_id": 0}) if s.get("id") else None
    if not sub:
        return
    if kind == "subscription.charged":
        p = (payload.get("payment") or {}).get("entity") or {}
        if p.get("id"):
            await record_autopay_charge(sub, p["id"])
        return
    status = {"subscription.halted": "halted", "subscription.pending": "halted", "subscription.cancelled": "cancelled",
              "subscription.completed": "completed", "subscription.activated": "active"}.get(kind)
    if not status:
        return
    await db.subscriptions.update_one({"id": sub["id"]}, {"$set": {"status": status}})
    if sub.get("membership_id"):
        await db.memberships.update_one({"id": sub["membership_id"]}, {"$set": {"autopay.status": status}})
    if status == "halted":
        await notify(sub["user_id"], "payment", "Autopay payment failed",
                     "We couldn't collect your membership payment. Please check your UPI/card mandate or renew from the Membership tab.",
                     "/(tabs)/membership", dedupe=f"halt:{sub['id']}:{s.get('paid_count')}")
