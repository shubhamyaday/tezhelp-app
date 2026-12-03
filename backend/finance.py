"""Business expenses and the financial-health dashboard on the admin Overview.
Revenue and job costs come from the payments and jobs themselves (see revenue.py); operating expenses are entered here. Every figure is computed on request, so the dashboard is always live."""
import calendar
from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    from backend import revenue as R
    from backend.vendor_money import ledger as vendor_ledger
    from backend import agent_cost as AC
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    import revenue as R
    from vendor_money import ledger as vendor_ledger
    import agent_cost as AC

finance_router = APIRouter(prefix="/api")
CATEGORIES = {"salaries": "Salaries (full-time team)", "marketing": "Marketing and ads", "tech": "Tech, servers and software", "gateway": "Payment gateway fees", "rent": "Rent and utilities",
              "supplies": "Supplies and products", "travel": "Travel and fuel", "professional": "Legal, accounting and compliance", "insurance": "Insurance", "other": "Other"}


def r2(x: float) -> float:
    return round(float(x) + 1e-9, 2)


def d_of(iso: str) -> date:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(IST).date()


# ------------------------------------------------------------------ expenses
class ExpenseIn(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    category: str
    description: str = Field(min_length=2, max_length=120)
    amount: float = Field(gt=0, le=10_000_000)              # before GST
    gst_rate: float = Field(default=0, ge=0, le=28)
    itc: bool = True                                        # GST paid can be claimed back as input credit
    payee: str = Field(default="", max_length=80)
    method: Literal["upi", "bank", "card", "cash"] = "bank"
    repeat: Literal["none", "monthly"] = "none"
    end_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str = Field(default="", max_length=300)


def _occurrences(e: dict, start: date, end: date) -> list[date]:
    first = date.fromisoformat(e["date"])
    last = date.fromisoformat(e["end_date"]) if e.get("end_date") else None
    if e.get("repeat") != "monthly":
        return [first] if start <= first <= end else []
    out, y, m = [], first.year, first.month
    while date(y, m, 1) <= end:
        d = date(y, m, min(first.day, calendar.monthrange(y, m)[1]))
        if d >= first and (not last or d <= last) and start <= d <= end:
            out.append(d)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _expense_rows(items: list[dict], start: date, end: date) -> list[dict]:
    rows = []
    for e in items:
        for d in _occurrences(e, start, end):
            gst = r2(e["amount"] * e["gst_rate"] / 100)
            rows.append({**{k: e.get(k) for k in ("id", "category", "description", "payee", "method", "repeat", "note", "gst_rate", "itc", "partner_id", "auto", "tds_pct", "tds_amount")}, "date": d.isoformat(), "amount": r2(e["amount"]), "gst": gst,
                         "total": r2(e["amount"] + gst), "recurring": e.get("repeat") == "monthly", "start_date": e["date"], "end_date": e.get("end_date")})
    return sorted(rows, key=lambda x: x["date"], reverse=True)


async def _all_expenses() -> list[dict]:
    return await db.expenses.find({"deleted": {"$ne": True}}, {"_id": 0}).to_list(2000)


def _check(body: ExpenseIn) -> None:
    if body.category not in CATEGORIES:
        raise HTTPException(400, "Choose one of the listed categories")
    try:
        date.fromisoformat(body.date)
        if body.end_date:
            date.fromisoformat(body.end_date)
    except ValueError:
        raise HTTPException(400, "Enter a valid date")
    if body.end_date and body.end_date < body.date:
        raise HTTPException(400, "The end date is before the start date")


def _not_auto(e: Optional[dict]) -> None:
    if e and e.get("auto"):
        raise HTTPException(409, "This salary comes from the partner's account. Change it on the partner's page.")


@finance_router.get("/admin/expenses")
async def list_expenses(month: Optional[str] = None, admin: dict = Depends(admin_only)):
    t = today_ist()
    month = month or t.strftime("%Y-%m")
    try:
        y, m = int(month[:4]), int(month[5:7])
        start, end = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    except (ValueError, IndexError):
        raise HTTPException(400, "Month should look like 2026-12")
    rows = _expense_rows(await _all_expenses(), start, end)
    by_cat: dict = {}
    for x in rows:
        c = by_cat.setdefault(x["category"], {"category": x["category"], "label": CATEGORIES.get(x["category"], x["category"]), "amount": 0.0, "gst": 0.0})
        c["amount"], c["gst"] = r2(c["amount"] + x["amount"]), r2(c["gst"] + x["gst"])
    agent = r2(sum((await AC.daily(start, end)).values()))
    if agent:
        by_cat["agent"] = {"category": "agent", "label": "Agent (AI) credits — automatic", "amount": agent, "gst": 0.0, "auto": True}
    return {"month": month, "rows": rows, "by_category": sorted(by_cat.values(), key=lambda c: -c["amount"]), "total": r2(sum(x["total"] for x in rows) + agent), "excl_gst": r2(sum(x["amount"] for x in rows) + agent),
            "agent_credits": agent, "gst": r2(sum(x["gst"] for x in rows)), "categories": [{"id": k, "label": v} for k, v in CATEGORIES.items()]}


@finance_router.post("/admin/expenses")
async def add_expense(body: ExpenseIn, admin: dict = Depends(admin_only)):
    _check(body)
    e = {"id": uid(), **body.model_dump(), "created_at": now_iso(), "created_by": admin["id"]}
    await db.expenses.insert_one(dict(e))
    await audit(admin, "expense_added", "expense", e["id"], {"amount": body.amount, "category": body.category})
    return e


@finance_router.put("/admin/expenses/{eid}")
async def edit_expense(eid: str, body: ExpenseIn, admin: dict = Depends(admin_only)):
    _check(body)
    _not_auto(await db.expenses.find_one({"id": eid, "deleted": {"$ne": True}}))
    res = await db.expenses.update_one({"id": eid, "deleted": {"$ne": True}}, {"$set": {**body.model_dump(), "updated_at": now_iso()}})
    if not res.matched_count:
        raise HTTPException(404, "Expense not found")
    await audit(admin, "expense_edited", "expense", eid, {})
    return {"ok": True}


@finance_router.delete("/admin/expenses/{eid}")
async def delete_expense(eid: str, admin: dict = Depends(admin_only)):
    _not_auto(await db.expenses.find_one({"id": eid, "deleted": {"$ne": True}}))
    res = await db.expenses.update_one({"id": eid, "deleted": {"$ne": True}}, {"$set": {"deleted": True, "deleted_at": now_iso(), "deleted_by": admin["id"]}})
    if not res.matched_count:
        raise HTTPException(404, "Expense not found")
    await audit(admin, "expense_deleted", "expense", eid, {})
    return {"ok": True}


# ------------------------------------------------------------------ settings
class FinSettingsIn(BaseModel):
    cash_balance: Optional[float] = Field(default=None, ge=-100_000_000, le=1_000_000_000)    # what is in the bank today
    monthly_revenue_target: Optional[float] = Field(default=None, ge=0, le=1_000_000_000)     # excl. GST


async def _settings() -> dict:
    return await db.settings.find_one({"id": "finance"}, {"_id": 0}) or {}


@finance_router.put("/admin/finance/settings")
async def save_settings(body: FinSettingsIn, admin: dict = Depends(admin_only)):
    upd = {k: v for k, v in body.model_dump().items() if v is not None}
    if "cash_balance" in upd:
        upd["cash_as_of"] = now_iso()
    await db.settings.update_one({"id": "finance"}, {"$set": upd}, upsert=True)
    return await _settings()


# ------------------------------------------------------------------ the dashboard
def _window(period: str) -> tuple[date, date, str]:
    t = today_ist()
    if period == "today":
        return t, t, "Today"
    if period == "week":
        return t - timedelta(days=t.weekday()), t, "This week"
    if period == "last_month":
        e = t.replace(day=1) - timedelta(days=1)
        return e.replace(day=1), e, "Last month"
    if period == "quarter":
        q = (t.month - 1) // 3 * 3 + 1
        return date(t.year, q, 1), t, "This quarter"
    return t.replace(day=1), t, "This month"


def _util(partners: list[dict], bookings: list[dict], start: date, end: date) -> dict:
    """Booked hours against hours the human partners were available. Only days up to today count."""
    end = min(end, today_ist())
    per, cap_total, booked_total = [], 0, 0
    for p in partners:
        pp = p.get("partner") or {}
        wk, leave = pp.get("weekly") or {}, set(pp.get("leave_dates") or [])
        cap, d = 0, start
        while d <= end:
            h = wk.get(str(d.weekday())) or {}
            if h.get("on") and d.isoformat() not in leave:
                cap += max(0, int(h["end"][:2]) * 60 + int(h["end"][3:]) - int(h["start"][:2]) * 60 - int(h["start"][3:]))
            d += timedelta(days=1)
        used = sum(int(b.get("duration_mins") or 0) for b in bookings if b.get("assigned_to") == p["id"] and b.get("date", "") <= end.isoformat())
        cap_total += cap
        booked_total += used
        per.append({"id": p["id"], "name": p["name"], "engagement": pp.get("engagement", "full_time"), "capacity_hours": round(cap / 60, 1), "booked_hours": round(used / 60, 1), "pct": round(used / cap * 100) if cap else 0})
    per.sort(key=lambda x: -x["pct"])
    return {"pct": round(booked_total / cap_total * 100) if cap_total else 0, "capacity_hours": round(cap_total / 60, 1), "booked_hours": round(booked_total / 60, 1), "partners": per}


@finance_router.get("/admin/finance/overview")
async def overview(period: str = "month", admin: dict = Depends(admin_only)):
    t = today_ist()
    start, end, label = _window(period)
    rows = await R.rows()
    for x in rows:
        x["d"] = d_of(x["at"])
    inw = [x for x in rows if start <= x["d"] <= end]
    src = {s: [x for x in inw if x["source"] == s] for s in R.SOURCES}

    def tot(rs, f):
        return r2(sum(x[f] for x in rs))
    gross, gst_out, net = tot(inw, "gross"), tot(inw, "gst"), tot(inw, "net")
    vendor_cost, partner_cost = tot(src["vendor"], "partner_cost"), tot(src["visit"], "partner_cost")
    exps = _expense_rows(await _all_expenses(), start, end)
    input_gst = r2(sum(x["gst"] for x in exps if x["itc"]))
    orders_n = sum(1 for x in inw if x["source"] != "membership")
    ag = await AC.summary(start, end, orders_n, net)
    agent_cost = ag["cost_inr"]
    opex = r2(sum(x["amount"] for x in exps) + agent_cost)                 # the agent's running cost is an operating expense
    gross_profit = r2(net - vendor_cost - partner_cost)
    profit = r2(gross_profit - opex)
    pct = lambda a, b: round(a / b * 100, 1) if b else 0.0  # noqa: E731

    # --- payouts: what has been paid in the window, and what is owed right now
    vp = [p async for p in db.vendor_payouts.find({}, {"_id": 0, "amount_inr": 1, "paid_at": 1})]
    pp_ = [p async for p in db.partner_payouts.find({}, {"_id": 0, "amount": 1, "paid_at": 1})]
    vendor_paid = r2(sum(p["amount_inr"] for p in vp if start <= d_of(p["paid_at"]) <= end))
    partner_paid = r2(sum(p["amount"] for p in pp_ if start <= d_of(p["paid_at"]) <= end))
    vendor_due = 0.0
    async for u in db.users.find({"role": "partner", "partner.type": "vendor"}, {"id": 1}):
        vendor_due += max(0.0, float((await vendor_ledger(u["id"]))["net_due_inr"]))
    partner_due = 0.0
    try:
        from backend.partner_pay import ledger as pledger
    except ModuleNotFoundError:
        from partner_pay import ledger as pledger
    async for u in db.users.find({"role": "partner", "partner.engagement": {"$in": ["part_time", "full_time"]}, "partner.type": {"$nin": ["vendor", "crew"]}}, {"id": 1}):
        partner_due += max(0.0, (await pledger(u["id"]))["due"])

    # --- bookings, customers, members
    sd, ed = start.isoformat(), end.isoformat()
    bks = await db.bookings.find({"date": {"$gte": sd, "$lte": ed}, "status": {"$in": ["confirmed", "in_progress", "completed"]}}, {"_id": 0, "assigned_to": 1, "duration_mins": 1, "type": 1, "status": 1, "date": 1}).to_list(5000)
    created = [b async for b in db.bookings.find({"status": {"$nin": ["pending_payment", "expired"]}}, {"_id": 0, "created_at": 1, "status": 1, "refund_status": 1})]
    created = [b for b in created if start <= d_of(b["created_at"]) <= end]
    cancelled = sum(1 for b in created if b["status"] == "cancelled")
    orders = [x for x in inw if x["source"] != "membership"]
    mems = await db.memberships.find({"status": "active"}, {"_id": 0, "plan_snapshot": 1, "autopay": 1, "end_date": 1, "start_date": 1}).to_list(5000)
    mrr = r2(sum(float((m.get("plan_snapshot") or {}).get("price") or 0) * 30 / max(1, int((m.get("plan_snapshot") or {}).get("duration_days") or 30)) for m in mems))
    new_members = sum(1 for m in mems if m.get("start_date") and start.isoformat() <= m["start_date"] <= end.isoformat())
    soon = (t + timedelta(days=7)).isoformat()
    renew7 = sum(1 for m in mems if m.get("end_date") and t.isoformat() <= m["end_date"] <= soon)
    new_customers = sum(1 for u in [u async for u in db.users.find({"role": "customer"}, {"created_at": 1})] if u.get("created_at") and start <= d_of(u["created_at"]) <= end)
    by_cust: dict = {}
    for x in rows:
        if x.get("customer_id") and x["d"] >= t - timedelta(days=90):
            by_cust[x["customer_id"]] = by_cust.get(x["customer_id"], 0) + 1
    repeat = pct(sum(1 for v in by_cust.values() if v > 1), len(by_cust))
    ratings = [r["rating"] async for r in db.reviews.find({"status": "approved"}, {"rating": 1})]
    humans = await db.users.find({"role": "partner", "status": "active", "partner.type": {"$nin": ["vendor", "crew"]}}, {"_id": 0}).to_list(500)
    util = _util(humans, bks, start, end)

    # --- cash
    paid_out = r2(vendor_paid + partner_paid + sum(x["total"] for x in exps) + agent_cost)
    st = await _settings()

    # --- this month: daily series, run-rate projection, break-even
    ms, me = t.replace(day=1), t.replace(day=calendar.monthrange(t.year, t.month)[1])
    mrows = [x for x in rows if ms <= x["d"] <= t]
    mexp_all = _expense_rows(await _all_expenses(), ms, me)
    agent_daily = await AC.daily(ms, t)
    days = []
    d = ms
    cum = 0.0
    while d <= t:
        rs = [x for x in mrows if x["d"] == d]
        rev = r2(sum(x["net"] for x in rs))
        var = r2(sum(x["partner_cost"] for x in rs))
        ox = r2(sum(e["amount"] for e in mexp_all if e["date"] == d.isoformat()) + agent_daily.get(d.isoformat(), 0.0))
        cum = r2(cum + rev - var - ox)
        days.append({"date": d.isoformat(), "revenue": rev, "costs": r2(var + ox), "cumulative_profit": cum})
        d += timedelta(days=1)
    elapsed, total_days = t.day, calendar.monthrange(t.year, t.month)[1]
    mtd_net, mtd_var = r2(sum(x["net"] for x in mrows)), r2(sum(x["partner_cost"] for x in mrows))
    last7 = [x for x in mrows if x["d"] > t - timedelta(days=7)]
    avg_mtd = mtd_net / elapsed
    avg7 = (sum(x["net"] for x in last7) / min(7, elapsed)) if elapsed else 0
    daily_rate = (avg_mtd + avg7) / 2 if elapsed >= 7 else avg_mtd
    proj_net = r2(mtd_net + daily_rate * (total_days - elapsed))
    var_ratio = mtd_var / mtd_net if mtd_net else 0.0
    proj_var = r2(proj_net * var_ratio)
    agent_mtd = sum(agent_daily.values())
    proj_agent = r2(agent_mtd + (agent_mtd / elapsed) * (total_days - elapsed)) if elapsed else 0.0       # keeps the month's pace for the days left
    proj_opex = r2(sum(e["amount"] for e in mexp_all) + proj_agent)                    # the whole month: what is already spent, plus recurring and dated bills still to come
    proj_profit = r2(proj_net - proj_var - proj_opex)
    contribution = (1 - var_ratio) if mtd_net else None
    fixed_month = proj_opex
    breakeven = r2(fixed_month / contribution) if contribution and contribution > 0 else None
    target = st.get("monthly_revenue_target")
    recurring_costs = r2(sum(e["amount"] for e in await _all_expenses() if e.get("repeat") == "monthly" and (not e.get("end_date") or e["end_date"] >= t.isoformat())))
    # burn over the last 30 days: cash out minus cash in
    l30 = t - timedelta(days=30)
    cash_in30 = sum(x["gross"] for x in rows if x["d"] > l30)
    out30 = sum((await AC.daily(l30 + timedelta(days=1), t)).values()) + sum(p["amount_inr"] for p in vp if d_of(p["paid_at"]) > l30) + sum(p["amount"] for p in pp_ if d_of(p["paid_at"]) > l30) + sum(x["total"] for x in _expense_rows(await _all_expenses(), l30 + timedelta(days=1), t))
    burn = r2(out30 - cash_in30)
    bal = st.get("cash_balance")
    runway = round(bal / (burn / 30), 0) if bal is not None and burn > 0 and bal > 0 else None
    return {
        "period": period, "label": label, "start": sd, "end": ed, "as_of": now_iso(),
        "revenue": {"gross": gross, "gst": gst_out, "net": net, "by_source": {s: {"gross": tot(rs, "gross"), "net": tot(rs, "net"), "gst": tot(rs, "gst"), "count": len(rs)} for s, rs in src.items()}},
        "costs": {"vendor_payout_accrued": vendor_cost, "partner_pay_accrued": partner_cost, "operating": opex, "total": r2(vendor_cost + partner_cost + opex),
                  "by_category": [{"category": k, "label": CATEGORIES[k], "amount": r2(sum(x["amount"] for x in exps if x["category"] == k))} for k in CATEGORIES if any(x["category"] == k for x in exps)]
                  + ([{"category": "agent", "label": "Agent (AI) credits", "amount": agent_cost}] if agent_cost else [])},
        "agent": ag,
        "profit": {"gross_profit": gross_profit, "gross_margin_pct": pct(gross_profit, net), "operating_profit": profit, "operating_margin_pct": pct(profit, net)},
        "gst": {"collected": gst_out, "input_credit": input_gst, "net_payable": r2(gst_out - input_gst), "note": "Vendor-job GST is an estimate (margin treated as including 18% GST)."},
        "payouts": {"vendor_paid": vendor_paid, "vendor_due_now": r2(vendor_due), "partner_paid": partner_paid, "partner_due_now": r2(partner_due)},
        "cash": {"in": gross, "out": paid_out, "net": r2(gross - paid_out), "balance": bal, "balance_as_of": st.get("cash_as_of"), "burn_30d": burn, "runway_days": runway},
        "kpis": {"orders": len(orders), "aov": r2(sum(x["gross"] for x in orders) / len(orders)) if orders else 0.0, "aov_net": r2(sum(x["net"] for x in orders) / len(orders)) if orders else 0.0,
                 "visits_scheduled": len(bks), "bookings_made": len(created), "cancellation_pct": pct(cancelled, len(created)), "new_customers": new_customers, "repeat_customer_pct": repeat,
                 "avg_rating": round(sum(ratings) / len(ratings), 2) if ratings else None, "cac": r2(sum(x["amount"] for x in exps if x["category"] == "marketing") / new_customers) if new_customers else None},
        "membership": {"revenue": tot(src["membership"], "net"), "active": len(mems), "new": new_members, "mrr": mrr, "arpu": r2(mrr / len(mems)) if mems else 0.0, "autopay_pct": pct(sum(1 for m in mems if (m.get("autopay") or {}).get("status") == "active"), len(mems)),
                       "renewals_due_7d": renew7, "share_of_revenue_pct": pct(tot(src["membership"], "net"), net)},
        "vendor": {"jobs": len(src["vendor"]), "margin": r2(tot(src["vendor"], "net")), "gross": tot(src["vendor"], "gross"), "paid_out_accrued": vendor_cost},
        "utilization": util,
        "projection": {"month": t.strftime("%Y-%m"), "days_elapsed": elapsed, "days_total": total_days, "daily_rate": r2(daily_rate), "mtd_net": mtd_net, "net_revenue": proj_net, "variable_costs": proj_var, "operating_expenses": proj_opex, "agent_credits": proj_agent,
                       "operating_profit": proj_profit, "margin_pct": pct(proj_profit, proj_net), "breakeven_net_revenue": breakeven, "target": target, "target_pct": pct(proj_net, target) if target else None,
                       "recurring_costs_monthly": recurring_costs, "mrr_covers_recurring_pct": pct(mrr, recurring_costs) if recurring_costs else None, "on_track": (proj_net >= breakeven) if breakeven else None},
        "daily": days,
        "settings": {"cash_balance": bal, "monthly_revenue_target": target},
        "notes": ["Revenue is counted when the customer pays; costs when the job is done or the expense is dated.", "Full-time salaries and other operating costs are whatever you record under Expenses."],
    }
