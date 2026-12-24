"""TezHelp laundry admin reports: revenue split (TezHelp share vs Pro share), business overview and analytics. Prefix /api/laundry/admin.

The money numbers come from the double-entry ledger, so they always agree with the Money screen. Breakdowns by service, area and Pro join the
ledger rows to their orders. A period is the last N days in India time (days=0 means all time); the overview also compares with the N days before."""
from collections import defaultdict
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends

try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
    from backend.partners import admin_only
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C
    from partners import admin_only

reports_router = APIRouter(prefix="/api/laundry/admin")
DONE = ("delivered", "closed", "claim_open")


def window(days: int, shift: int = 0):
    """(start, end) as UTC datetimes for the last `days` India-time days, ending today. `shift` moves it back by whole periods. days=0: all time."""
    today = ist(now()).date()
    if days <= 0:
        return (None, None) if not shift else (None, None)
    end_day = today - timedelta(days=days * shift)
    start = at_ist(end_day - timedelta(days=days - 1), "00:00")
    end = at_ist(end_day + timedelta(days=1), "00:00")
    return start, end


def _in(t: Optional[str], start, end) -> bool:
    if not t:
        return False
    d = parse(t)
    return (start is None or d >= start) and (end is None or d < end)


def _day(t: str) -> str:
    return ist(parse(t)).date().isoformat()


def order_money(o: dict) -> dict:
    """One order's money, always in the same order: order value (price of the laundry + Trust & Safety Fee), less any discount, is the sale amount;
    the sale amount splits into the Pro's share and TezHelp's share; GST is added on top, and the customer pays sale amount + GST.
    Uses the final bill once the laundry has been weighed, the booking estimate before that. A cancelled order is worth nothing."""
    if o.get("status") == "cancelled":
        return {"order_value": 0, "discount": 0, "sale": 0, "pro": 0, "tezhelp": 0, "gst": 0, "customer_pays": 0, "final": True, "cancelled": True}
    q = o.get("final") or o.get("quote") or {}
    value = int(q.get("subtotal", 0)) + int(q.get("fee", 0))
    disc = int(q.get("discount", 0))
    sale = value - disc
    pro = int(o.get("pro_earning") or q.get("pro_share") or 0)
    return {"order_value": value, "discount": disc, "sale": sale, "pro": pro, "tezhelp": sale - pro, "gst": int(q.get("gst", 0)), "customer_pays": sale + int(q.get("gst", 0)), "final": bool(o.get("final")), "cancelled": False}


async def pilot_ids(db) -> set:
    return {o["id"] async for o in db.ld_orders.find({"source": "pilot"}, {"_id": 0, "id": 1})}


async def revenue_totals(start, end, only: Optional[str] = None, pilots: Optional[set] = None) -> dict:
    """Money for one period from the ledger: what was billed, who got what, and what TezHelp spent on offers.
    `only` = "app" or "pilot" keeps just that kind of order (a ledger row belongs to an order through its ref); GST paid and Pro payouts belong to neither, so they show only in the total."""
    db = C._db()
    pilots = pilots if pilots is not None else (await pilot_ids(db) if only else set())
    q: dict = {}
    if start is not None:
        q["at"] = {"$gte": iso(start), "$lt": iso(end)}
    billed = pro = disc = 0
    credits = refunds = claims = tips = 0
    cash = gst = fees = gst_billed = gst_paid = cancel_fees = 0
    cash_in = cash_back = paid_pros = 0
    orders = set()
    async for e in db.ld_ledger.find(q, {"_id": 0}):
        k, a, d, c = e["kind"], e["account"], e["debit"], e["credit"]
        if only and (k in ("gst_payment", "payout") or ((e["ref"] in pilots) != (only == "pilot"))):
            continue
        if k == "payout" and a == "gateway":
            paid_pros += c
            continue
        if a == "gst_payable":
            if k == "gst_payment":
                gst_paid += d - c                                   # GST handed over to the government
            else:
                gst += c - d
                gst_billed += c if k == "delivery" else 0
        elif a == "fee_revenue":
            fees += c - d
        elif a == "cancel_fee_revenue":
            cancel_fees += c - d
        elif k == "delivery":
            if a == "revenue":
                billed += c
                pro += d
                if c:
                    orders.add(e["ref"])
            elif a == "marketing":
                disc += d
        elif k in ("late_credit", "referral", "goodwill") and a == "marketing":
            credits += d
        elif k in ("late_refund", "refund") and a == "revenue":
            refunds += d
        elif k == "claim" and a == "claims":
            claims += d
        elif k == "tip" and a.startswith("pro_payable"):
            tips += c
        elif k in ("topup", "pilot_payment", "pilot_refund_undo") and a == "gateway":
            cash += d
            cash_in += d
        elif k in ("pilot_refund", "pilot_payment_undo") and a == "gateway":
            cash -= c
            cash_back += c
    commission = billed - pro
    net = commission + fees + cancel_fees - disc - credits - refunds - claims
    kept = commission + fees + cancel_fees - disc                                  # what TezHelp keeps of what customers paid, before late credits, refunds and claims
    return {"order_value": billed + fees + cancel_fees, "sale": billed + fees + cancel_fees - disc, "cancel_fees": cancel_fees, "customers_paid": billed + fees + cancel_fees - disc + gst_billed, "gst_billed": gst_billed, "tezhelp_kept": kept, "gst_paid": gst_paid, "orders": len(orders), "billed": billed, "pro_share": pro, "tezhelp_commission": commission, "discounts": disc, "credits_given": credits, "refunds": refunds,
            "claims": claims, "tezhelp_net": net, "money_received": cash, "cash_in": cash_in, "cash_back": cash_back, "paid_to_pros": paid_pros, "gst_collected": gst, "trust_fees": fees, "tips": tips,
            "take_rate": round(commission * 100 / billed, 1) if billed else 0, "net_margin": round(net * 100 / billed, 1) if billed else 0,
            "avg_order": round(billed / len(orders)) if orders else 0}


def _bucket() -> dict:
    return {"n": 0, "sale": 0, "gst": 0, "customer_pays": 0}


def _add(b: dict, m: dict):
    b["n"] += 1
    b["sale"] += m["sale"]
    b["gst"] += m["gst"]
    b["customer_pays"] += m["customer_pays"]


async def pipeline(db, start, end) -> dict:
    """Orders by stage, split into app and pilot: booked in the period, delivered in the period, in progress right now, cancelled in the period.
    Money is the order's own sale amount and what the customer pays (final bill once weighed, the estimate before that)."""
    out = {k: {s: _bucket() for s in ("app", "pilot", "total")} for k in ("booked", "delivered", "active", "cancelled")}
    async for o in db.ld_orders.find({}, {"_id": 0}):
        src = "pilot" if o.get("source") == "pilot" else "app"
        st = o["status"]
        if st == "cancelled":
            if _in(o.get("created_at"), start, end):
                m = order_money({**o, "status": "booked"})                            # what it would have been worth
                for k in (src, "total"):
                    _add(out["cancelled"][k], m)
            continue
        m = order_money(o)
        if _in(o.get("created_at"), start, end):
            for k in (src, "total"):
                _add(out["booked"][k], m)
        if st in DONE and _in(o.get("delivered_at"), start, end):
            for k in (src, "total"):
                _add(out["delivered"][k], m)
        if st in ACTIVE_STATUSES:
            for k in (src, "total"):
                _add(out["active"][k], m)
    return out


async def pilot_money(db, start, end) -> dict:
    """The pilot orders' own money, so the admin can see what has been collected on the QR and what is still to collect."""
    rows = []
    due = due_n = advance = advance_n = back = 0
    async for o in db.ld_orders.find({"source": "pilot"}, {"_id": 0}).sort("created_at", -1):
        st = o["status"]
        target = 0 if st == "cancelled" else int((o.get("final") or o.get("quote") or {}).get("payable", 0))
        paid = int(o.get("paid", 0))
        owe = max(0, target - paid)
        if st != "cancelled" and owe:
            due += owe
            due_n += 1
        back += max(0, paid - target)                                                  # received but not owed any more (cancelled or overpaid): to be given back
        if st in ACTIVE_STATUSES and paid:
            advance += paid
            advance_n += 1
        if len(rows) < 60 and (_in(o.get("created_at"), start, end) or _in(o.get("delivered_at"), start, end)):
            rows.append({"id": o["id"], "no": o["no"], "name": o.get("customer_name", ""), "status": st, "channel": o.get("channel", ""), "partner_code": o.get("partner_code", ""),
                         "at": o.get("created_at"), "total": target, "paid": paid, "due": owe, "refund_due": max(0, paid - target) if st != "cancelled" else paid})
    return {"to_collect": due, "to_collect_orders": due_n, "to_refund": back, "paid_in_progress": advance, "paid_in_progress_orders": advance_n, "orders": rows}


@reports_router.get("/revenue")
async def revenue(days: int = 30, admin: dict = Depends(admin_only)):
    db = C._db()
    start, end = window(days)
    pilots = await pilot_ids(db)
    totals = await revenue_totals(start, end)
    by_source = {"app": await revenue_totals(start, end, "app", pilots), "pilot": await revenue_totals(start, end, "pilot", pilots)}
    q: dict = {"kind": "delivery", "account": "revenue"}
    if start is not None:
        q["at"] = {"$gte": iso(start), "$lt": iso(end)}
    rows = [e async for e in db.ld_ledger.find(q, {"_id": 0})]
    mk: dict = {"kind": "delivery", "account": "marketing"}
    if start is not None:
        mk["at"] = q["at"]
    disc_by_order = {e["ref"]: e["debit"] async for e in db.ld_ledger.find(mk, {"_id": 0, "ref": 1, "debit": 1})}
    ids = list({e["ref"] for e in rows})
    orders = {o["id"]: o async for o in db.ld_orders.find({"id": {"$in": ids}}, {"_id": 0})}
    pros = {p["id"]: p async for p in db.ld_pros.find({}, {"_id": 0, "id": 1, "name": 1})}
    by_day, by_svc, by_pin, by_pro = (defaultdict(lambda: defaultdict(int)) for _ in range(4))
    for e in rows:
        o = orders.get(e["ref"], {})
        for bucket, key in ((by_day, _day(e["at"])), (by_svc, f"{o.get('service', '?')}|{o.get('speed', '?')}"), (by_pin, o.get("pincode") or "?"), (by_pro, o.get("pro_id") or "?")):
            b = bucket[key]
            b["billed"] += e["credit"]
            b["pro"] += e["debit"]
            b["discount"] += disc_by_order.get(e["ref"], 0)
            if e["credit"]:
                b["orders"] += 1
                b["grams"] += (o.get("final_grams") or o.get("est_grams") or 0) if e["credit"] else 0
    def fin(k, v, **extra):
        return {"key": k, "orders": v["orders"], "kg": round(v["grams"] / 1000, 1), "billed": v["billed"], "pro_share": v["pro"], "tezhelp": v["billed"] - v["pro"],
                "tezhelp_after_discount": v["billed"] - v["pro"] - v["discount"], "discount": v["discount"], "take_rate": round((v["billed"] - v["pro"]) * 100 / v["billed"], 1) if v["billed"] else 0, "pro_pct": round(v["pro"] * 100 / v["billed"], 2) if v["billed"] else 0, **extra}
    # a continuous day axis so quiet days show as zero
    series = []
    if by_day:
        first = min(by_day) if start is None else start and ist(start).date().isoformat()
        last = max(by_day) if start is None else ist(end - timedelta(days=1)).date().isoformat()
        from datetime import date
        d, stop = date.fromisoformat(first), date.fromisoformat(last)
        while d <= stop:
            series.append(fin(d.isoformat(), by_day.get(d.isoformat(), defaultdict(int))))
            d += timedelta(days=1)
    elif start is not None:
        from datetime import date
        d = ist(start).date()
        while d < ist(end).date():
            series.append(fin(d.isoformat(), defaultdict(int)))
            d += timedelta(days=1)
    owed = 0
    async for e in db.ld_ledger.find({"account": {"$regex": "^pro_payable:"}}, {"_id": 0, "debit": 1, "credit": 1}):
        owed += e["credit"] - e["debit"]
    wallets = 0
    async for e in db.ld_ledger.find({"account": {"$regex": "^cust_credit:"}}, {"_id": 0, "debit": 1, "credit": 1}):
        wallets += e["credit"] - e["debit"]
    wal: dict = defaultdict(int)
    async for e in db.ld_ledger.find({"account": {"$regex": "^cust_credit:"}}, {"_id": 0, "account": 1, "debit": 1, "credit": 1}):
        wal[e["account"]] += e["credit"] - e["debit"]
    wallet_customers = sum(1 for v in wal.values() if v > 0)
    recent = []
    for oid in sorted(ids, key=lambda i: orders.get(i, {}).get("delivered_at") or "", reverse=True)[:60]:
        o = orders.get(oid)
        if o:
            recent.append({"id": oid, "no": o.get("no"), "service": o.get("service"), "speed": o.get("speed"), "at": o.get("delivered_at") or o.get("created_at"), "source": "pilot" if o.get("source") == "pilot" else "app",
                           "paid": int(o.get("paid", 0)), "due": int(o.get("balance_due", 0)), **order_money(o)})
    prev = None
    if days > 0:
        ps, pe = window(days, 1)
        prev = await revenue_totals(ps, pe)
    return {"days": days, "totals": totals, "by_source": by_source, "pipeline": await pipeline(db, start, end), "pilot": await pilot_money(db, start, end), "previous": prev, "owed_to_pros": owed, "wallet_balances": wallets, "wallet_customers": wallet_customers, "orders": recent,
            "by_day": series,
            "by_service": sorted((fin(k, v) for k, v in by_svc.items()), key=lambda r: -r["billed"]),
            "by_pincode": sorted((fin(k, v) for k, v in by_pin.items()), key=lambda r: -r["billed"])[:30],
            "top_pros": sorted((fin(k, v, name=(pros.get(k) or {}).get("name", "Unknown")) for k, v in by_pro.items()), key=lambda r: -r["pro_share"])[:15],
            "gst": await gst_position(db), "declared": await declared_split(),
            "discount_spend": await discount_spend(db, totals, rows, disc_by_order, orders, start, end)}


async def discount_spend(db, totals: dict, rows: list, disc_by_order: dict, orders: dict, start, end) -> dict:
    """What TezHelp is spending to win customers: coupon discounts on delivered orders (by code), credits it handed out (late, referral, goodwill),
    and the discounts already promised on orders still in progress, which will land on the books when they are delivered."""
    by_code: dict = defaultdict(lambda: {"orders": 0, "spent": 0, "sales": 0})
    for e in rows:
        if not e["credit"]:
            continue
        d = disc_by_order.get(e["ref"], 0)
        if d:
            o = orders.get(e["ref"]) or {}
            b = by_code[o.get("coupon") or ("Ambassador program" if ((o.get("final") or o.get("quote") or {}).get("ambassador") or {}).get("discount") else "Other")]
            b["orders"] += 1
            b["spent"] += d
            b["sales"] += e["credit"]
    q: dict = {"account": "marketing", "kind": {"$in": ["late_credit", "referral", "goodwill"]}}
    if start is not None:
        q["at"] = {"$gte": iso(start), "$lt": iso(end)}
    cred: dict = defaultdict(int)
    async for e in db.ld_ledger.find(q, {"_id": 0, "kind": 1, "debit": 1, "credit": 1}):
        cred[e["kind"]] += e["debit"] - e["credit"]
    pending, pending_n = 0, 0
    async for o in db.ld_orders.find({"status": {"$in": list(ACTIVE_STATUSES)}, "quote.discount": {"$gt": 0}}, {"_id": 0, "quote.discount": 1}):
        pending += o["quote"]["discount"]
        pending_n += 1
    billed, n = totals["billed"], totals["orders"]
    total = totals["discounts"] + totals["credits_given"]
    return {"discounts": totals["discounts"], "credits": totals["credits_given"], "total": total,
            "pct_of_sales": round(totals["discounts"] * 100 / billed, 1) if billed else 0, "total_pct_of_sales": round(total * 100 / billed, 1) if billed else 0,
            "per_order": totals["discounts"] // n if n else 0, "orders_with_discount": len(disc_by_order), "orders": n,
            "of_commission_pct": round(totals["discounts"] * 100 / totals["tezhelp_commission"], 1) if totals["tezhelp_commission"] else 0,
            "by_coupon": sorted(({"code": k, **v, "pct_of_sales": round(v["spent"] * 100 / v["sales"], 1) if v["sales"] else 0} for k, v in by_code.items()), key=lambda r: -r["spent"]),
            "credit_kinds": {"late": cred.get("late_credit", 0), "referral": cred.get("referral", 0), "goodwill": cred.get("goodwill", 0)},
            "committed": pending, "committed_orders": pending_n}


async def declared_split() -> list:
    """The split the admin has set, per service and speed: what the customer pays per kg and the Pro's and TezHelp's exact share of it."""
    cfg = await get_config()
    out = []
    for sv, speeds in cfg["prices"].items():
        for sp, e in speeds.items():
            pct = float(e["commission_pct"])
            out.append({"key": f"{sv}|{sp}", "customer": int(e["customer"]), "tezhelp_pct": pct, "pro_pct": round(100 - pct, 2), "pro_rate": int(e["pro"]), "tezhelp_rate": int(e["tezhelp"])})
    return out


async def gst_position(db) -> dict:
    """GST: what is still to be paid to the government (all time), by month, and the payments already recorded."""
    months: dict = defaultdict(lambda: {"collected": 0, "paid": 0})
    to_pay = 0
    async for e in db.ld_ledger.find({"account": "gst_payable"}, {"_id": 0, "at": 1, "kind": 1, "debit": 1, "credit": 1}):
        to_pay += e["credit"] - e["debit"]
        m = ist(parse(e["at"])).strftime("%Y-%m")
        if e["kind"] == "gst_payment":
            months[m]["paid"] += e["debit"]
        else:
            months[m]["collected"] += e["credit"] - e["debit"]
    pays = [p async for p in db.ld_gst_payments.find({}, {"_id": 0}).sort("at", -1).limit(10)]
    return {"to_pay": to_pay, "months": [{"month": m, **v} for m, v in sorted(months.items(), reverse=True)[:6]], "payments": pays}


@reports_router.get("/analytics")
async def analytics(days: int = 30, admin: dict = Depends(admin_only)):
    db = C._db()
    start, end = window(days)
    orders = [o async for o in db.ld_orders.find({}, {"_id": 0, "otp": 0})]
    created = [o for o in orders if _in(o.get("created_at"), start, end)]
    delivered = [o for o in orders if o["status"] in DONE and _in(o.get("delivered_at"), start, end)]
    cancelled = [o for o in created if o["status"] == "cancelled"]
    late = [o for o in delivered if o.get("late")]
    rated = [o["rating"] for o in delivered if o.get("rating")]
    waits = [(parse(o["assigned_at"]) - parse(o["created_at"])).total_seconds() / 60 for o in created if o.get("assigned_at")]
    n_del = len(delivered)
    # days axis
    ser: dict = defaultdict(lambda: {"created": 0, "delivered": 0, "cancelled": 0})
    for o in created:
        ser[_day(o["created_at"])]["created"] += 1
        if o["status"] == "cancelled":
            ser[_day(o["created_at"])]["cancelled"] += 1
    for o in delivered:
        ser[_day(o["delivered_at"])]["delivered"] += 1
    from datetime import date
    series = []
    if ser or start is not None:
        first = ist(start).date() if start is not None else date.fromisoformat(min(ser))
        last = ist(end - timedelta(days=1)).date() if start is not None else date.fromisoformat(max(ser))
        d = first
        while d <= last:
            series.append({"date": d.isoformat(), **ser.get(d.isoformat(), {"created": 0, "delivered": 0, "cancelled": 0})})
            d += timedelta(days=1)
    # customers
    prior_orders: dict = defaultdict(int)
    for o in orders:
        if o["status"] != "cancelled":
            prior_orders[o["customer_id"]] += 1
    buyers = {o["customer_id"] for o in created if o["status"] != "cancelled"}
    repeat = [c for c in buyers if prior_orders[c] >= 2]
    first_order_in_range = set()
    firsts: dict = {}
    for o in sorted((x for x in orders if x["status"] != "cancelled"), key=lambda x: x["created_at"]):
        firsts.setdefault(o["customer_id"], o)
    for c, o in firsts.items():
        if _in(o["created_at"], start, end):
            first_order_in_range.add(c)
    new_signups = await db.users.count_documents({"role": "customer", "status": {"$ne": "guest"}, **({"created_at": {"$gte": iso(start), "$lt": iso(end)}} if start is not None else {})})
    # mix
    mix: dict = defaultdict(lambda: {"orders": 0, "grams": 0})
    for o in created:
        if o["status"] != "cancelled":
            m = mix[f"{o['service']}|{o['speed']}"]
            m["orders"] += 1
            m["grams"] += o.get("final_grams") or o.get("est_grams") or 0
    slots: dict = defaultdict(int)
    wd: dict = defaultdict(int)
    for o in created:
        if o["status"] != "cancelled":
            slots[o.get("slot", {}).get("label") or o.get("slot", {}).get("start", "?")] += 1
            wd[ist(parse(o["created_at"])).strftime("%a")] += 1
    # coupons
    cq: dict = {"status": "used"}
    if start is not None:
        cq["at"] = {"$gte": iso(start), "$lt": iso(end)}
    cp: dict = defaultdict(lambda: {"uses": 0, "discount": 0})
    async for u in db.ld_coupon_uses.find(cq, {"_id": 0}):
        cp[u["code"]]["uses"] += 1
        cp[u["code"]]["discount"] += u.get("discount", 0)
    with_coupon = sum(1 for o in created if (o.get("quote") or {}).get("coupon"))
    # supply and demand by pincode
    pros = [p async for p in db.ld_pros.find({}, {"_id": 0, "pincode": 1, "status": 1, "online": 1, "total_n": 1})]
    wl: dict = defaultdict(int)
    async for w in db.ld_waitlist.find({}, {"_id": 0, "pincode": 1}):
        wl[w["pincode"]] += 1
    area: dict = defaultdict(lambda: {"orders": 0, "pros": 0, "waitlist": 0})
    for o in created:
        if o["status"] != "cancelled":
            area[o.get("pincode") or "?"]["orders"] += 1
    for p in pros:
        if p["status"] == "active":
            area[p.get("pincode") or "?"]["pros"] += 1
    for pin, n in wl.items():
        area[pin]["waitlist"] = n
    claims = await db.ld_claims.count_documents({"at": {"$gte": iso(start), "$lt": iso(end)}} if start is not None else {})
    active = [p for p in pros if p["status"] == "active"]
    return {
        "days": days,
        "orders": {"created": len(created), "delivered": n_del, "pilot_created": sum(1 for o in created if o.get("source") == "pilot"), "pilot_delivered": sum(1 for o in delivered if o.get("source") == "pilot"), "cancelled": len(cancelled), "cancel_rate": round(len(cancelled) * 100 / len(created), 1) if created else 0,
                   "open_now": sum(1 for o in orders if o["status"] in ACTIVE_STATUSES)},
        "quality": {"on_time_rate": round((n_del - len(late)) * 100 / n_del, 1) if n_del else None, "late": len(late), "avg_rating": round(sum(rated) / len(rated), 2) if rated else None,
                    "ratings": len(rated), "low_ratings": sum(1 for r in rated if r <= 3), "claims": claims, "claims_per_100": round(claims * 100 / n_del, 1) if n_del else 0,
                    "avg_assign_minutes": round(sum(waits) / len(waits), 1) if waits else None},
        "customers": {"signups": new_signups, "ordering": len(buyers), "new_buyers": len(first_order_in_range & buyers), "repeat": len(repeat),
                      "repeat_rate": round(len(repeat) * 100 / len(buyers), 1) if buyers else 0},
        "pros": {"active": len(active), "online": sum(1 for p in active if p.get("online")), "pending": sum(1 for p in pros if p["status"] == "applied"),
                 "jobs_per_pro": round(n_del / len(active), 1) if active else 0},
        "series": series,
        "mix": sorted(({"key": k, "orders": v["orders"], "kg": round(v["grams"] / 1000, 1)} for k, v in mix.items()), key=lambda r: -r["orders"]),
        "slots": sorted(({"key": k, "orders": v} for k, v in slots.items()), key=lambda r: -r["orders"])[:8],
        "weekdays": [{"key": d, "orders": wd.get(d, 0)} for d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")],
        "coupons": {"orders_with_coupon": with_coupon, "share": round(with_coupon * 100 / len(created), 1) if created else 0, "discount": sum(v["discount"] for v in cp.values()),
                    "codes": sorted(({"code": k, **v} for k, v in cp.items()), key=lambda r: -r["uses"])[:8]},
        "areas": sorted(({"pincode": k, **v} for k, v in area.items()), key=lambda r: (-r["orders"], -r["waitlist"]))[:30],
    }
