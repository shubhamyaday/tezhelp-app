"""Service-level reports: how well vendors, our own partners and Tez are doing. Numbers come only from what actually happened.

A rate is left empty (None) when there is nothing to measure it against, rather than shown as 0% or 100%.
"""
from datetime import timedelta
from statistics import median
from typing import Optional

from fastapi import APIRouter, Depends, Query

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    import backend.vendors as V
    import backend.vendor_ops as VO
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    import vendors as V
    import vendor_ops as VO

reports_router = APIRouter(prefix="/api")

# Below these a vendor or partner is shown as "watch". They are guides for the team, not automatic penalties.
TARGETS = {"completion_rate": 85, "on_time_rate": 80, "quote_rate": 50, "median_quote_hours": 6, "redo_rate": 15, "acceptance_minutes": 60, "partner_on_time_rate": 85}
GRACE_MIN = 15


def _pct(n: int, d: int) -> Optional[int]:
    return round(100 * n / d) if d else None


def _med(xs: list, nd: int = 1) -> Optional[float]:
    return round(median(xs), nd) if xs else None


def _hours(a, b) -> Optional[float]:
    x, y = V._parse(a), V._parse(b)
    return (y - x).total_seconds() / 3600 if x and y and y >= x else None


async def vendor_scorecards(since: str) -> list[dict]:
    by: dict[str, list] = {}
    async for l in db.vendor_leads.find({"created_at": {"$gte": since}}, {"_id": 0}):
        by.setdefault(l["vendor_id"], []).append(l)
    out = []
    for vid, leads in by.items():
        u = await db.users.find_one({"id": vid}, {"partner": 1, "name": 1}) or {}
        quoted = [l for l in leads if l.get("quote")]
        booked = [l for l in leads if (l.get("payment") or {}).get("paid_at")]
        done = [l for l in booked if l.get("done_at")]
        failed = [l for l in booked if l["status"] in ("vendor_cancelled", "no_show")]
        timed = [l for l in booked if l.get("started_at") and (l.get("schedule") or {}).get("end_at")]
        on_time = [l for l in timed if V._parse(l["started_at"]) <= V._parse(l["schedule"]["end_at"])]
        ratings = [l["feedback"]["rating"] for l in leads if l.get("feedback") and l["feedback"].get("rating")]
        row = {"vendor_id": vid, "business_name": ((u.get("partner") or {}).get("vendor") or {}).get("business_name") or u.get("name", ""),
               "requests": len(leads), "quoted": len(quoted), "quote_rate": _pct(len(quoted), len(leads)),
               "median_quote_hours": _med([h for h in (_hours(l["created_at"], l["quote"].get("at")) for l in quoted) if h is not None]),
               "booked": len(booked), "win_rate": _pct(len(booked), len(quoted)), "jobs_done": len(done),
               "completion_rate": _pct(len(done), len(done) + len(failed)), "vendor_cancelled": sum(1 for l in failed if l["status"] == "vendor_cancelled"), "no_shows": sum(1 for l in failed if l["status"] == "no_show"),
               "on_time_rate": _pct(len(on_time), len(timed)), "redo_rate": _pct(sum(1 for l in done if l.get("redo_count")), len(done)),
               "avg_rating": round(sum(ratings) / len(ratings), 1) if ratings else None, "reviews": len(ratings)}
        watch = []
        if row["completion_rate"] is not None and row["completion_rate"] < TARGETS["completion_rate"]:
            watch.append(f"Completion {row['completion_rate']}%")
        if row["on_time_rate"] is not None and row["on_time_rate"] < TARGETS["on_time_rate"]:
            watch.append(f"On time {row['on_time_rate']}%")
        if row["redo_rate"] is not None and row["redo_rate"] > TARGETS["redo_rate"]:
            watch.append(f"Re-dos {row['redo_rate']}%")
        if row["quote_rate"] is not None and row["requests"] >= 3 and row["quote_rate"] < TARGETS["quote_rate"]:
            watch.append(f"Quotes only {row['quote_rate']}% of requests")
        if row["median_quote_hours"] is not None and row["median_quote_hours"] > TARGETS["median_quote_hours"]:
            watch.append(f"Slow to quote ({row['median_quote_hours']}h)")
        row["watch"] = watch
        out.append(row)
    out.sort(key=lambda r: (-len(r["watch"]), -r["requests"], r["business_name"].lower()))
    return out


async def case_speed(since: str) -> dict:
    by: dict[str, list] = {}
    async for l in db.vendor_leads.find({"created_at": {"$gte": since}}, {"_id": 0}):
        by.setdefault(l["request_id"], []).append(l)
    first_quote, to_booking, quoted_6h = [], [], 0
    for leads in by.values():
        start = min(l["created_at"] for l in leads)
        qs = [h for h in (_hours(start, l["quote"].get("at")) for l in leads if l.get("quote")) if h is not None]
        if qs:
            first_quote.append(min(qs))
            quoted_6h += 1 if min(qs) <= 6 else 0
        paid = [h for h in (_hours(start, (l.get("payment") or {}).get("paid_at")) for l in leads) if h is not None]
        if paid:
            to_booking.append(min(paid))
    flagged = await db.case_events.count_documents({"at": {"$gte": since}, "kind": {"$in": ["vendor_silent", "delay_escalated", "no_show_flag", "no_time_agreed", "schedule_stuck"]}})
    return {"cases": len(by), "with_quote": len(first_quote), "median_hours_to_first_quote": _med(first_quote), "median_hours_to_booking": _med(to_booking),
            "quoted_within_6h_pct": _pct(quoted_6h, len(by)), "delay_flags": flagged}


async def partner_scorecards(since_date: str, today: str) -> list[dict]:
    by: dict[str, list] = {}
    async for b in db.bookings.find({"date": {"$gte": since_date, "$lte": today}, "status": {"$in": ["confirmed", "in_progress", "completed"]}, "assigned_to": {"$nin": ["", None]}}, {"_id": 0}):
        by.setdefault(b["assigned_to"], []).append(b)
    declines: dict[str, int] = {}
    async for b in db.bookings.find({"date": {"$gte": since_date}, "declined_by": {"$exists": True}}, {"declined_by": 1}):
        for pid in b.get("declined_by") or []:
            declines[pid] = declines.get(pid, 0) + 1
    out = []
    for pid, bs in by.items():
        u = await db.users.find_one({"id": pid}, {"name": 1, "partner": 1}) or {}
        if (u.get("partner") or {}).get("type") == "vendor":
            continue
        acks = []
        for b in bs:
            a = b.get("partner_ack") or {}
            if a.get("status") == "accepted":
                h = _hours(a.get("asked_at"), a.get("at"))
                if h is not None:
                    acks.append(h * 60)
        started = [b for b in bs if b.get("started_at")]
        on_time = []
        for b in started:
            try:
                due = VO.slot_start(b["date"], b["slot"]) + timedelta(minutes=GRACE_MIN)
            except Exception:  # noqa: BLE001
                continue
            if V._parse(b["started_at"]) <= due:
                on_time.append(b)
        row = {"partner_id": pid, "name": u.get("name", ""), "engagement": (u.get("partner") or {}).get("engagement"), "jobs": len(bs), "completed": sum(1 for b in bs if b["status"] == "completed"),
               "median_acceptance_minutes": _med(acks, 0), "declined": declines.get(pid, 0), "late_flags": sum(1 for b in bs if "late_escalate" in (b.get("palerts") or {})),
               "no_show_flags": sum(1 for b in bs if "no_show_flag" in (b.get("palerts") or {})), "on_time_rate": _pct(len(on_time), len(started))}
        watch = []
        if row["on_time_rate"] is not None and row["on_time_rate"] < TARGETS["partner_on_time_rate"]:
            watch.append(f"On time {row['on_time_rate']}%")
        if row["median_acceptance_minutes"] is not None and row["median_acceptance_minutes"] > TARGETS["acceptance_minutes"]:
            watch.append(f"Slow to accept ({int(row['median_acceptance_minutes'])} min)")
        if row["no_show_flags"]:
            watch.append(f"{row['no_show_flags']} no-show flag(s)")
        row["watch"] = watch
        out.append(row)
    out.sort(key=lambda r: (-len(r["watch"]), -r["jobs"], r["name"].lower()))
    return out


async def agent_summary(since: str) -> dict:
    rows = await db.agent_drafts.find({"created_at": {"$gte": since}}, {"_id": 0, "status": 1, "decided_by": 1, "created_at": 1, "decided_at": 1, "skill": 1}).to_list(5000)
    st = {}
    for r in rows:
        st[r["status"]] = st.get(r["status"], 0) + 1
    auto = sum(1 for r in rows if r["status"] == "executed" and r.get("decided_by") == "Tez (auto)")
    decided = st.get("executed", 0) + st.get("rejected", 0) - auto
    waits = [h * 60 for h in (_hours(r["created_at"], r.get("decided_at")) for r in rows if r["status"] in ("executed", "rejected") and r.get("decided_by") != "Tez (auto)") if h is not None]
    by_skill: dict[str, int] = {}
    for r in rows:
        by_skill[r["skill"]] = by_skill.get(r["skill"], 0) + 1
    return {"drafts": len(rows), "executed": st.get("executed", 0), "automatic": auto, "approved_by_people": st.get("executed", 0) - auto, "rejected": st.get("rejected", 0), "stale": st.get("stale", 0),
            "failed": st.get("failed", 0), "pending": st.get("pending", 0), "approval_rate": _pct(st.get("executed", 0) - auto, decided) if decided > 0 else None,
            "median_minutes_to_decide": _med(waits, 0), "by_skill": by_skill}


async def build(days: int, now=None) -> dict:
    now = now or V._now()
    since = V._iso(now - timedelta(days=days))
    today = today_ist().isoformat()
    since_date = (today_ist() - timedelta(days=days)).isoformat()
    return {"days": days, "targets": TARGETS, "vendors": await vendor_scorecards(since), "cases": await case_speed(since),
            "partners": await partner_scorecards(since_date, today), "agent": await agent_summary(since)}


@reports_router.get("/admin/reports/sla")
async def sla_report(days: int = Query(30, ge=7, le=180), admin: dict = Depends(admin_only)):
    return await build(days)
