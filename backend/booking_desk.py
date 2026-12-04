"""Admin: the Bookings desk. One list for every booking (members and regular customers, free and paid, one-time and recurring), who it is
allocated to, and what is at risk. Built so that no booking can be missed: anything without a partner, a partner who hasn't accepted,
a visit past its time, an unpaid booking, and a recurring visit that has no slot or no next date all show up in "needs action",
whatever day they are on.

Read-only except one nudge to a customer. Assigning, rescheduling, refunds and extras stay in the booking screen so there is one set of rules.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

try:
    from backend.core import *  # noqa
    from backend.admin import mark_members
    from backend.member_visits import visit_rows
except ModuleNotFoundError:
    from core import *  # noqa
    from admin import mark_members
    from member_visits import visit_rows

desk_router = APIRouter(prefix="/api/admin/booking-desk")

OPEN = ("confirmed", "in_progress")
RANK = {"critical": 0, "warn": 1, "ok": 2}
SOON_H = 24            # an unallocated booking starting inside this is critical
WATCH_DAYS = 7         # unallocated further out than this is still listed, just lower down


def _starts_in_h(b: dict, now: datetime) -> Optional[float]:
    try:
        return (slot_datetime(b["date"], b["slot"]) - now).total_seconds() / 3600
    except Exception:  # noqa: BLE001
        return None


def assess(v: dict, b: dict, now: datetime) -> dict:
    """Allocation state and risk for one booking, with plain reasons. `v` is the visit row; `b` the raw booking."""
    st = v["status"]
    h = _starts_in_h(b, now)
    reasons: list[dict] = []

    def add(level: str, text: str):
        reasons.append({"level": level, "text": text})

    p = v["partner"]
    ack = (p or {}).get("ack")
    member = bool(b.get("member"))
    alloc = "n/a"
    if st in OPEN:
        if not p:
            alloc = "unassigned"
            if h is not None and h < 0:
                add("critical", "No partner and the visit time has passed")
            elif h is not None and h <= SOON_H:
                add("critical", f"No partner, starts in {max(1, round(h))}h")
            elif member:
                add("critical", "Member visit with no partner")
            elif h is not None and h <= WATCH_DAYS * 24:
                add("warn", "No partner allocated yet")
            else:
                add("warn", "No partner allocated yet (further out)")
        elif ack == "pending":
            alloc = "awaiting_accept"
            add("critical" if (h is not None and h <= SOON_H) else "warn", "Partner has not accepted")
        elif ack == "declined":
            alloc = "declined"
            add("critical", "Partner declined")
        else:
            alloc = "allocated" if st == "confirmed" else "in_progress"
        if b.get("at_risk"):
            add("critical", f"Partner can't make it: {(b.get('at_risk') or {}).get('reason', 'at risk')}")
        if "no_show_flag" in (b.get("palerts") or {}) and (b.get("progress") or "assigned") == "assigned":
            add("critical", "Partner hasn't turned up")
        elif st == "confirmed" and h is not None and h < -0.5 and (b.get("progress") or "assigned") in ("assigned", ""):
            add("critical", "Past its start time and not started")
        if int((b.get("site_otp") or {}).get("attempts", 0)) >= 5:
            add("warn", "Start code locked")
    elif st == "pending_payment":
        alloc = "n/a"
        add("warn", "Payment pending")
    elif st == "completed":
        alloc = "done"
        if v.get("review") and int(v["review"]["rating"]) <= 2:
            add("warn", "Low rating")
    if b.get("needs_admin") and st in OPEN:
        add("critical" if (h is not None and h <= SOON_H) else "warn", b.get("needs_admin_reason") or "Needs admin")
    if any(x["status"] == "pending_admin" for x in v.get("extras") or []):
        add("warn", "Extra work awaiting your OK")
    if b.get("refund_status") == "requested":
        add("warn", "Refund requested")
    risk = "critical" if any(r["level"] == "critical" for r in reasons) else "warn" if reasons else "ok"
    return {"alloc": alloc, "risk": risk, "reasons": reasons, "starts_in_h": None if h is None else round(h, 1)}


def _type_tags(v: dict, b: dict) -> dict:
    return {"member": bool(b.get("member")), "pay": v["kind"] if b.get("member") else ("paid" if v["to_collect"] > 0 else "free"),
            "recurring": (b.get("frequency") or "once") != "once" or bool(b.get("series_id"))}


async def _series_items(now: datetime, today: str) -> list[dict]:
    """Recurring plans where the next visit is not a booking yet. These are the ones that quietly get missed."""
    items: list[dict] = []
    users: dict = {}

    async def cust(uid):
        if uid not in users:
            users[uid] = await db.users.find_one({"id": uid}, {"_id": 0, "name": 1, "mobile": 1}) or {}
        return users[uid]

    open_ids = set()
    async for t in db.home_visit_tasks.find({"kind": "series_visit", "status": {"$in": ["proposed", "needs_scheduling"]}}, {"_id": 0}):
        u = await cust(t["user_id"])
        open_ids.add(t.get("series_id"))
        ns = t["status"] == "needs_scheduling"
        near = bool(t.get("date")) and t["date"] <= (today_ist() + timedelta(days=2)).isoformat()
        items.append({"id": t["id"], "kind": "series_task", "series_id": t.get("series_id"), "user_id": t["user_id"], "customer_name": u.get("name"), "customer_mobile": u.get("mobile"),
                      "title": t.get("title"), "date": t.get("date"), "slot": t.get("slot"), "status": t["status"],
                      "risk": "critical" if ns else "warn" if near else "ok",
                      "reason": "No free slot was found. Schedule this visit by hand." if ns else ("Proposed visit is close and the customer hasn't confirmed it" if near else "Waiting for the customer to confirm the next visit")})
    async for s in db.booking_series.find({"status": "active"}, {"_id": 0}):
        if s["id"] in open_ids:
            continue
        nxt = await db.bookings.find_one({"series_id": s["id"], "date": {"$gte": today}, "status": {"$in": ["confirmed", "in_progress", "pending_payment"]}}, {"_id": 0, "date": 1})
        if nxt:
            continue
        due = (datetime.fromisoformat(s["last_date"]).date() + timedelta(days=s["interval_days"])) if s.get("last_date") else None
        if due and due <= today_ist() + timedelta(days=7):         # inside the lead window and nothing proposed yet: the scheduler hasn't made one
            u = await cust(s["user_id"])
            items.append({"id": s["id"], "kind": "series_gap", "series_id": s["id"], "user_id": s["user_id"], "customer_name": u.get("name"), "customer_mobile": u.get("mobile"),
                          "title": f"{s['service_name']} ({s['frequency']})", "date": due.isoformat(), "slot": s.get("slot"), "status": "no_next_visit",
                          "risk": "warn" if due >= today_ist() else "critical", "reason": "Recurring plan has no next visit booked or proposed"})
    items.sort(key=lambda x: (RANK[x["risk"]], x.get("date") or "9999"))
    return items


async def build_desk(view: str = "attention", kind: str = "", pay: str = "", freq: str = "", partner: str = "", day: str = "", q: str = "") -> dict:
    now = datetime.now(timezone.utc)
    today = today_ist().isoformat()
    tomorrow = (today_ist() + timedelta(days=1)).isoformat()
    await expire_stale_pending()
    f: dict = {"status": {"$ne": "expired"}}
    if q:
        f["$or"] = [{"code": {"$regex": q, "$options": "i"}}, {"customer_name": {"$regex": q, "$options": "i"}}, {"customer_mobile": {"$regex": q.replace("+", r"\+")}}]
    since = (today_ist() - timedelta(days=30)).isoformat()
    open_f = {**f, "status": {"$in": list(OPEN) + ["pending_payment"]}}      # every open booking, however far ahead
    recent_f = {**f, "date": {"$gte": since}}                                # plus the last 30 days of everything else, for history and ratings
    raw = {b["id"]: b for b in await db.bookings.find(open_f, {"_id": 0, "idempotency_key": 0}).limit(1500).to_list(1500)}
    for b in await db.bookings.find(recent_f, {"_id": 0, "idempotency_key": 0}).sort([("date", -1), ("slot", -1)]).limit(1500).to_list(1500):
        raw.setdefault(b["id"], b)
    rows = await mark_members(list(raw.values()))
    by_id = {b["id"]: b for b in rows}
    visits = await visit_rows(rows, today, tomorrow)
    names: dict = {}
    for v in visits:
        b = by_id[v["id"]]
        v.update(assess(v, b, now))
        v["tags"] = _type_tags(v, b)
        h = b.get("household_snapshot") or {}
        v["home"] = {"flat": h.get("flat"), "society": h.get("society"), "locality": h.get("locality"), "city": h.get("city")}
        v["units"] = b.get("units")
        v["duration_mins"] = b.get("duration_mins")
        v["admin_note"] = b.get("admin_note") or ""
        if v["partner"] and v["partner"]["id"] not in names:
            u = await db.users.find_one({"id": v["partner"]["id"]}, {"_id": 0, "mobile": 1}) or {}
            names[v["partner"]["id"]] = u.get("mobile")
        if v["partner"]:
            v["partner"]["mobile"] = names.get(v["partner"]["id"])

    open_rows = [v for v in visits if v["status"] in OPEN + ("pending_payment",)]
    series = await _series_items(now, today)
    cutoff = since
    rated = [v["review"]["rating"] for v in visits if v["review"] and v["date"] >= cutoff]
    crit = [v for v in open_rows if v["risk"] == "critical"]
    unalloc = [v for v in open_rows if v["alloc"] == "unassigned"]
    waiting = [v for v in open_rows if v["alloc"] == "awaiting_accept"]
    due72 = [v for v in open_rows if v["status"] == "confirmed" and v["starts_in_h"] is not None and v["starts_in_h"] <= 72]
    covered72 = [v for v in due72 if v["alloc"] in ("allocated", "in_progress")]
    todays = [v for v in visits if v["date"] == today and v["status"] != "cancelled"]
    series_crit = [x for x in series if x["risk"] == "critical"]
    score_bad = len(crit) + len(series_crit)
    health = {
        "level": "red" if score_bad else "amber" if (unalloc or waiting or [x for x in series if x["risk"] == "warn"] or any(v["risk"] == "warn" for v in open_rows)) else "green",
        "headline": (f"{score_bad} booking(s) need action now" if score_bad else "Everything due soon is covered" if not (unalloc or waiting) else "Some bookings still need a partner or an accept"),
        "allocation_pct": round(100 * len(covered72) / len(due72)) if due72 else 100,
        "due_72h": len(due72), "covered_72h": len(covered72),
        "unallocated": len(unalloc), "awaiting_accept": len(waiting), "critical": len(crit), "series_attention": len(series_crit) + len([x for x in series if x["risk"] == "warn"]),
        "today": {"total": len(todays), "done": sum(1 for v in todays if v["status"] == "completed"), "in_progress": sum(1 for v in todays if v["status"] == "in_progress"),
                  "to_go": sum(1 for v in todays if v["status"] in ("confirmed", "pending_payment"))},
        "payment_due": sum(1 for v in open_rows if v["status"] == "pending_payment"), "refunds": sum(1 for v in visits if "Refund requested" in [r["text"] for r in v["reasons"]]),
        "extras_waiting": sum(1 for v in visits if any(x["status"] == "pending_admin" for x in v["extras"])),
        "avg_rating_30d": round(sum(rated) / len(rated), 1) if rated else None, "low_ratings_30d": sum(1 for r in rated if r <= 2),
        "completed_30d": sum(1 for v in visits if v["status"] == "completed" and v["date"] >= cutoff),
        "cancelled_30d": sum(1 for v in visits if v["status"] == "cancelled" and v["date"] >= cutoff),
    }
    mix = {"member": sum(1 for v in open_rows if v["tags"]["member"]), "regular": sum(1 for v in open_rows if not v["tags"]["member"]),
           "free": sum(1 for v in open_rows if v["tags"]["pay"] == "free"), "paid": sum(1 for v in open_rows if v["tags"]["pay"] != "free"),
           "recurring": sum(1 for v in open_rows if v["tags"]["recurring"]), "one_time": sum(1 for v in open_rows if not v["tags"]["recurring"])}

    strip = []
    for i in range(7):
        d = (today_ist() + timedelta(days=i)).isoformat()
        rows_d = [v for v in open_rows if v["date"] == d and v["status"] != "pending_payment"] + ([v for v in visits if v["date"] == d and v["status"] == "completed"] if i == 0 else [])
        strip.append({"date": d, "total": len(rows_d), "unallocated": sum(1 for v in rows_d if v["alloc"] == "unassigned"), "awaiting": sum(1 for v in rows_d if v["alloc"] == "awaiting_accept"),
                      "critical": sum(1 for v in rows_d if v["risk"] == "critical")})
    load: dict = {}
    for v in open_rows:
        if v["partner"] and v["date"] <= (today_ist() + timedelta(days=3)).isoformat() and v["status"] != "pending_payment":
            e = load.setdefault(v["partner"]["id"], {"id": v["partner"]["id"], "name": v["partner"]["name"], "today": 0, "next_3d": 0})
            e["next_3d"] += 1
            e["today"] += 1 if v["date"] == today else 0
    partners = sorted(load.values(), key=lambda x: (-x["today"], x["name"] or ""))

    # ---- the requested list
    if view == "today":
        out = sorted([v for v in visits if v["date"] == today and v["status"] != "cancelled"], key=lambda v: (v["status"] == "completed", v["slot"]))
    elif view == "attention":
        out = sorted([v for v in open_rows if v["risk"] != "ok"], key=lambda v: (RANK[v["risk"]], v["date"], v["slot"]))
    elif view == "allocation":
        out = sorted([v for v in open_rows if v["alloc"] in ("unassigned", "awaiting_accept", "declined")], key=lambda v: (v["alloc"] != "unassigned", v["date"], v["slot"]))
    elif view == "upcoming":
        out = sorted([v for v in open_rows if v["date"] > today], key=lambda v: (v["date"], v["slot"]))
    elif view == "recurring":
        out = sorted([v for v in visits if v["tags"]["recurring"] and v["status"] != "cancelled"], key=lambda v: (v["date"] < today, v["date"], v["slot"]))
    elif view == "done":
        out = [v for v in visits if v["status"] == "completed"]
    elif view == "cancelled":
        out = [v for v in visits if v["status"] == "cancelled"]
    else:
        out = sorted(visits, key=lambda v: (v["date"], v["slot"]), reverse=True)
    if day:
        out = [v for v in out if v["date"] == day]
    if kind in ("member", "regular"):
        out = [v for v in out if v["tags"]["member"] == (kind == "member")]
    if pay in ("free", "paid"):
        out = [v for v in out if (v["tags"]["pay"] == "free") == (pay == "free")]
    if freq in ("once", "recurring"):
        out = [v for v in out if v["tags"]["recurring"] == (freq == "recurring")]
    if partner:
        out = [v for v in out if (v["partner"] or {}).get("id") == partner]
    counts = {"today": len([v for v in visits if v["date"] == today and v["status"] != "cancelled"]), "attention": len([v for v in open_rows if v["risk"] != "ok"]) + len(series),
              "allocation": len([v for v in open_rows if v["alloc"] in ("unassigned", "awaiting_accept", "declined")]),
              "upcoming": len([v for v in open_rows if v["date"] > today]), "recurring": len([v for v in visits if v["tags"]["recurring"] and v["status"] != "cancelled"]) + len(series)}
    return {"as_of": now_iso(), "health": health, "mix": mix, "strip": strip, "partners": partners, "counts": counts, "bookings": out[:300],
            "series": series if view in ("attention", "recurring", "all") and not (kind or pay or partner or day) else []}


@desk_router.get("")
async def desk(view: str = "attention", kind: str = "", pay: str = "", freq: str = "", partner: str = "", day: str = "", q: str = "", admin: dict = Depends(admin_user)):
    return await build_desk(view, kind, pay, freq, partner, day, q)


@desk_router.post("/tasks/{tid}/nudge")
async def nudge_task(tid: str, admin: dict = Depends(admin_user)):
    """Remind the customer to confirm a proposed recurring visit."""
    t = await db.home_visit_tasks.find_one({"id": tid, "kind": "series_visit", "status": {"$in": ["proposed", "needs_scheduling"]}}, {"_id": 0})
    if not t:
        raise HTTPException(404, "That visit is no longer waiting")
    if t["status"] != "proposed":
        raise HTTPException(400, "This one has no slot yet. Schedule it by hand first")
    await notify(t["user_id"], "booking_reminder", "Please confirm your next visit", f"{t['title']} on {t['date']} at {t['slot']}. Review and book in My Home.", "/my-home", dedupe=f"nudge:{tid}:{today_ist().isoformat()}")
    await audit(admin, "series_visit_nudged", "home_visit_task", tid)
    return {"ok": True}
