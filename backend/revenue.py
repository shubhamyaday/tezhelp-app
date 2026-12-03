"""Admin revenue: every rupee collected, split into membership, TezHelp's own home visits, and vendor jobs, with GST and what is paid out.
All figures are built from the payments and jobs themselves, one row per payment or job, so a total can always be traced to its rows."""
from collections import defaultdict
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    import backend.vendors as V
    from backend.vendor_money import payable_inr
    from backend.contact import VENDOR_GST_RATE
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    import vendors as V
    from vendor_money import payable_inr
    from contact import VENDOR_GST_RATE

revenue_router = APIRouter(prefix="/api")
SOURCES = ("membership", "visit", "vendor")


def _r(x: float) -> float:
    return round(float(x) + 1e-9, 2)


def _month(ts: str) -> str:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(IST).strftime("%Y-%m")


def _incl(gross: float, rate: float) -> tuple[float, float]:
    """(net, gst) out of an amount that includes GST."""
    net = _r(gross / (1 + rate / 100))
    return net, _r(gross - net)


async def rows() -> list[dict]:
    out: list[dict] = []
    # ---- memberships: first payments and add-ons through checkout, renewals through autopay
    plans = {p["id"]: p async for p in db.plans.find({}, {"_id": 0, "id": 1, "name": 1, "gst_rate": 1})}
    async for o in db.orders.find({"status": "PAID", "kind": {"$in": ["membership", "membership_addon"]}}, {"_id": 0}):
        at = o.get("paid_at") or o["created_at"]
        plan = plans.get((o.get("intent") or {}).get("plan_id")) or {}
        rate = float(plan.get("gst_rate", 18))
        net, gst = _incl(o["amount"], rate)
        out.append({"id": o["id"], "at": at, "month": _month(at), "source": "membership", "title": (plan.get("name") or "Custom membership") + (" add-on" if o["kind"] == "membership_addon" else ""),
                    "customer_id": o.get("user_id"), "gross": _r(o["amount"]), "gst": gst, "net": net, "partner_cost": 0.0, "tez_net": net, "gst_rate": rate, "breakup": [{"name": "Membership (excl. GST)", "amount": net}, {"name": f"GST {rate:g}%", "amount": gst}]})
    async for p in db.payments_log.find({"kind": "autopay"}, {"_id": 0}):
        net, gst = _incl(p["amount"], 18)
        out.append({"id": p.get("id") or p.get("subscription_id"), "at": p["at"], "month": _month(p["at"]), "source": "membership", "title": "Membership renewal (autopay)", "customer_id": p.get("user_id"),
                    "gross": _r(p["amount"]), "gst": gst, "net": net, "partner_cost": 0.0, "tez_net": net, "gst_rate": 18.0, "breakup": [{"name": "Renewal (excl. GST)", "amount": net}, {"name": "GST 18%", "amount": gst}]})
    # ---- TezHelp's own services: booked and paid visits
    async for b in db.bookings.find({"status": {"$in": ["confirmed", "in_progress", "completed"]}, "payment_status": "paid"}, {"_id": 0}):
        total = float(b.get("total") or 0)
        if total <= 0:
            continue
        lines = [{"name": l["name"] + (f" × {l['qty']}" if l.get("qty", 1) > 1 else "") + (" (covered)" if l.get("covered") else ""), "amount": l.get("amount", 0), "gst": l.get("gst", 0), "kind": l.get("kind")} for l in b.get("lines") or []]
        fee = _r(sum(l["amount"] for l in b.get("lines") or [] if l.get("kind") == "platform_fee"))
        out.append({"id": b["id"], "at": b["created_at"], "month": _month(b["created_at"]), "source": "visit", "title": f"{b.get('service_name', 'Visit')} · {b.get('code', '')}".strip(" ·"),
                    "customer_id": b.get("user_id"), "customer_name": b.get("customer_name"), "gross": _r(total), "gst": _r(b.get("gst") or 0), "net": _r(b.get("subtotal") or 0), "partner_cost": _r(((b.get("partner_pay") or b.get("partner_cost_plan")) or {}).get("amount") or 0), "partner_cost_planned": not b.get("partner_pay") and bool((b.get("partner_cost_plan") or {}).get("amount")), "tez_net": _r((b.get("subtotal") or 0) - (((b.get("partner_pay") or b.get("partner_cost_plan")) or {}).get("amount") or 0)),
                    "platform_fee": fee, "extras": _r(b.get("extras_total") or 0), "breakup": lines + ([{"name": f"Part-time partner pay ({b.get('assigned_name')})", "amount": -_r(b['partner_pay']['amount'])}] if b.get("partner_pay") else []), "partner": b.get("assigned_name")})
    # ---- vendor jobs: the customer pays quote + margin; the vendor's quote is paid out
    async for l in db.vendor_leads.find({"payment": {"$ne": None}}, {"_id": 0}):
        pay = l.get("payment") or {}
        if not pay.get("amount") or l["status"] in ("cancelled", "vendor_cancelled", "no_show") and (l.get("refund") or {}).get("status") != "pending" and not (l.get("refund") or {}).get("amount_inr"):
            continue
        at = pay.get("paid_at") or l.get("awarded_at") or l.get("created_at")
        if not at:
            continue
        rf = float((l.get("refund") or {}).get("amount_inr") or 0) if (l.get("refund") or {}).get("status") == "refunded" else 0.0
        paid = float(pay["amount"]) + float(l.get("extras_paid_inr") or 0) - rf
        cost = payable_inr(l)
        margin = _r(paid - cost)
        m_net, m_gst = _incl(max(margin, 0), VENDOR_GST_RATE)
        r = await db.te_requests.find_one({"_id": l["request_id"]}, {"category": 1, "customer_id": 1}) or {}
        u = await db.users.find_one({"id": l["vendor_id"]}, {"name": 1, "partner.vendor.business_name": 1}) or {}
        vname = ((u.get("partner") or {}).get("vendor") or {}).get("business_name") or u.get("name")
        out.append({"id": l["id"], "at": at, "month": _month(at), "source": "vendor", "title": f"{(r.get('category') or 'Vendor job').replace('_', ' ').title()} · {l.get('booking_code', '')}".strip(" ·"), "customer_id": r.get("customer_id"),
                    "gross": _r(paid), "gst": m_gst, "net": m_net, "partner_cost": _r(cost), "tez_net": m_net, "gst_rate": VENDOR_GST_RATE, "partner": vname, "refunded": _r(rf),
                    "breakup": [{"name": "Customer paid", "amount": _r(float(pay['amount']))}] + ([{"name": "Extra work paid", "amount": _r(float(l.get('extras_paid_inr') or 0))}] if l.get("extras_paid_inr") else [])
                                + ([{"name": "Refunded", "amount": -_r(rf)}] if rf else []) + [{"name": f"Paid to {vname}", "amount": -_r(cost)}, {"name": "TezHelp margin (incl. GST)", "amount": margin}, {"name": f"GST on margin {VENDOR_GST_RATE:g}% (assumed)", "amount": m_gst}]})
    return out


def _sum(rs: list[dict]) -> dict:
    return {"count": len(rs), "gross": _r(sum(x["gross"] for x in rs)), "gst": _r(sum(x["gst"] for x in rs)), "net": _r(sum(x["net"] for x in rs)),
            "partner_cost": _r(sum(x["partner_cost"] for x in rs)), "tez_net": _r(sum(x["tez_net"] for x in rs))}


@revenue_router.get("/admin/revenue/overview")
async def overview(month: Optional[str] = None, months: int = 6, admin: dict = Depends(admin_only)):
    allr = await rows()
    t = today_ist()
    keys, y, m = [], t.year, t.month
    for _ in range(max(1, min(months, 24))):
        keys.append(f"{y}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    month = month if month in keys else keys[0]
    trend = []
    for k in keys:
        mr = [x for x in allr if x["month"] == k]
        trend.append({"month": k, **_sum(mr), **{s: _r(sum(x["gross"] for x in mr if x["source"] == s)) for s in SOURCES}})
    cur = [x for x in allr if x["month"] == month]
    by_source = {s: _sum([x for x in cur if x["source"] == s]) for s in SOURCES}
    visit = [x for x in cur if x["source"] == "visit"]
    by_source["visit"] |= {"platform_fees": _r(sum(x.get("platform_fee", 0) for x in visit)), "extras": _r(sum(x.get("extras", 0) for x in visit))}
    jobs = sorted(cur, key=lambda x: x["at"], reverse=True)
    names = {u["id"]: u.get("name") async for u in db.users.find({"id": {"$in": list({x.get("customer_id") for x in jobs if x.get("customer_id")})}}, {"id": 1, "name": 1})}
    for x in jobs:
        x["customer_name"] = x.get("customer_name") or names.get(x.get("customer_id")) or ""
    active = await db.memberships.count_documents({"status": "active"})
    return {"month": month, "months": keys, "summary": _sum(cur), "sources": by_source, "trend": list(reversed(trend)), "jobs": jobs, "active_members": active,
            "notes": ["Membership and visit GST come from the invoices. Vendor GST is an estimate: TezHelp's margin is treated as including 18% GST.", "Refunded amounts are already taken off vendor jobs."]}
