"""Admin: live board of member visits. Free vs paid, who is allocated, where the visit is right now, feedback and what needs attention.

Read-only. Changing a visit (assign, reschedule, cancel, status) stays in the booking screen so there is one place with the rules."""
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends

try:
    from backend.core import *  # noqa
    from backend.admin import mark_members
except ModuleNotFoundError:
    from core import *  # noqa
    from admin import mark_members

visits_router = APIRouter(prefix="/api/admin")
STEPS = ("assigned", "on_the_way", "arrived", "started", "completed")
OPEN = ("confirmed", "in_progress")


def visit_kind(b: dict) -> str:
    """free = fully covered by the plan; free_plus_paid = covered visit with extras to pay; paid = member rates, nothing covered."""
    if b.get("covered"):
        return "free_plus_paid" if float(b.get("total") or 0) > 0 else "free"
    return "paid"


def flags_for(b: dict, review: Optional[dict], today: str, tomorrow: str, extras: Optional[list] = None) -> list[str]:
    out = []
    if any(x["status"] == "pending_admin" for x in extras or []):
        out.append("Extra work awaiting your OK")
    if any(x["status"] == "pending_customer" for x in extras or []):
        out.append("Extra work awaiting customer")
    if int((b.get("site_otp") or {}).get("attempts", 0)) >= 5:
        out.append("Start code locked")
    if b.get("needs_admin"):
        out.append("Needs admin")
    if b["status"] == "confirmed" and not b.get("assigned_to") and b["date"] <= tomorrow:
        out.append("No partner yet")
    ack = (b.get("partner_ack") or {}).get("status")
    if b["status"] == "confirmed" and b.get("assigned_to") and ack == "pending":
        out.append("Partner has not accepted")
    if b["status"] == "confirmed" and b["date"] < today:
        out.append("Past its date, not started")
    if b["status"] == "pending_payment":
        out.append("Payment pending")
    if b.get("refund_status") == "requested":
        out.append("Refund requested")
    if review and int(review.get("rating") or 5) <= 2:
        out.append("Low rating")
    return out


@visits_router.get("/member-visits")
async def member_visits(view: str = "today", q: str = "", admin: dict = Depends(admin_user)):
    return await board(view, q, "member")


@visits_router.get("/regular-visits")
async def regular_visits(view: str = "today", q: str = "", admin: dict = Depends(admin_user)):
    """Same live board for customers without a membership: one-time paid bookings."""
    return await board(view, q, "regular")


async def visit_rows(rows: list[dict], today: str, tomorrow: str) -> list[dict]:
    """Everything an admin needs to see about each booking (members and regular customers alike)."""
    past = {}
    regular_ids = list({b["user_id"] for b in rows if not b.get("member")})
    if regular_ids:      # how often this customer has already booked: the first-time vs returning signal
        async for u in db.bookings.aggregate([{"$match": {"status": "completed", "user_id": {"$in": regular_ids}}}, {"$group": {"_id": "$user_id", "n": {"$sum": 1}}}]):
            past[u["_id"]] = u["n"]
    reviews = {r["booking_id"]: r async for r in db.reviews.find({"booking_id": {"$in": [b["id"] for b in rows]}}, {"_id": 0})}
    extras_by: dict[str, list] = {}
    async for x in db.booking_extras.find({"booking_id": {"$in": [b["id"] for b in rows]}}, {"_id": 0}).sort("created_at", 1):
        extras_by.setdefault(x["booking_id"], []).append(x)
    members: dict[str, dict] = {}
    out = []
    for b in rows:
        if b["user_id"] not in members:
            m = await active_membership(b["user_id"]) if b.get("member") else None
            if m:
                mv = await membership_view(m)
                cr = await addon_credits(m)
                members[b["user_id"]] = {"plan": mv.get("plan_name"), "visits_remaining": mv["visits_remaining"], "visits_total": mv["visits_total"],
                                         "ends": m["end_date"], "addon_credits_left": cr["remaining"], "addon_credits_per_month": cr["per_month"]}
            else:
                members[b["user_id"]] = None
        r = reviews.get(b["id"])
        lines = b.get("lines") or []
        kind = visit_kind(b)
        step = b.get("progress") or ("assigned" if b.get("assigned_to") else "")
        hist = (b.get("history") or [])[-1:] or [{}]
        out.append({
            "id": b["id"], "code": b["code"], "service_name": b["service_name"], "customer_name": b["customer_name"], "customer_mobile": b["customer_mobile"],
            "user_id": b["user_id"], "date": b["date"], "slot": b["slot"], "status": b["status"], "frequency": b.get("frequency"),
            "kind": kind, "to_collect": float(b.get("total") or 0), "amount_paid": float(b.get("amount_paid") or 0), "payment_status": b.get("payment_status"),
            "free_addons": int(b.get("free_addons") or 0),
            "covered_lines": [l["name"] for l in lines if l.get("covered") and l["kind"] == "service"],
            "paid_lines": [{"name": l["name"], "amount": l["amount"]} for l in lines if not l.get("covered") and l["kind"] != "platform_fee" and l["amount"] > 0],
            "partner": {"id": b.get("assigned_to"), "name": b.get("assigned_name"), "ack": (b.get("partner_ack") or {}).get("status") or ("accepted" if b.get("assigned_to") else None),
                        "step": step, "step_no": STEPS.index(step) + 1 if step in STEPS else 0,
                        "on_the_way_at": b.get("on_the_way_at"), "arrived_at": b.get("arrived_at"), "start_code_used": bool((b.get("site_otp") or {}).get("used")), "started_at": b.get("started_at"), "completed_at": b.get("completed_at")} if b.get("assigned_to") else None,
            "last_event": {"at": hist[0].get("at"), "event": hist[0].get("event")},
            "review": {"rating": r["rating"], "comment": r.get("comment", ""), "status": r.get("status")} if r else None,
            "membership": members[b["user_id"]], "past_completed": past.get(b["user_id"], 0),
            "photos": {"before": sum(1 for p in b.get("photos") or [] if p.get("kind") == "before"), "after": sum(1 for p in b.get("photos") or [] if p.get("kind") == "after")},
            "extras": [{"id": x["id"], "status": x["status"], "total": x["total"], "custom": x.get("custom"), "names": [l["name"] for l in x["lines"]]} for x in extras_by.get(b["id"], [])],
            "extras_total": float(b.get("extras_total") or 0), "flags": flags_for(b, r, today, tomorrow, extras_by.get(b["id"]))})
    return out


async def board(view: str, q: str, who: str) -> dict:
    today = today_ist().isoformat()
    tomorrow = (today_ist() + timedelta(days=1)).isoformat()
    await expire_stale_pending()
    f: dict = {"status": {"$nin": ["expired"]}}
    if q:
        f["$or"] = [{"code": {"$regex": q, "$options": "i"}}, {"customer_name": {"$regex": q, "$options": "i"}}, {"customer_mobile": {"$regex": q.replace("+", r"\+")}}]
    rows = await mark_members(await db.bookings.find(f, {"_id": 0, "idempotency_key": 0}).sort([("date", -1), ("slot", -1)]).to_list(400))
    rows = [b for b in rows if b["member"] == (who == "member")]
    out = await visit_rows(rows, today, tomorrow)
    counts = {
        "today": sum(1 for v in out if v["date"] == today and v["status"] in OPEN + ("completed",)),
        "in_progress": sum(1 for v in out if v["status"] == "in_progress"),
        "unassigned": sum(1 for v in out if "No partner yet" in v["flags"]),
        "awaiting_accept": sum(1 for v in out if "Partner has not accepted" in v["flags"]),
        "attention": sum(1 for v in out if v["flags"] and v["status"] != "cancelled"),
        "extras_waiting_admin": sum(1 for v in out if any(x["status"] == "pending_admin" for x in v["extras"])),
        "payment_due": sum(1 for v in out if "Payment pending" in v["flags"]),
        "cancelled": sum(1 for v in out if v["status"] == "cancelled"),
        "completed_today": sum(1 for v in out if v["date"] == today and v["status"] == "completed"),
    }
    rated = [v["review"]["rating"] for v in out if v["review"]]
    counts["avg_rating"] = round(sum(rated) / len(rated), 1) if rated else None
    if view == "today":
        out = [v for v in out if v["date"] == today and v["status"] != "cancelled"]
        out.sort(key=lambda v: (v["status"] == "completed", v["slot"]))
    elif view == "upcoming":
        out = [v for v in out if v["date"] > today and v["status"] in OPEN + ("pending_payment",)]
        out.sort(key=lambda v: (v["date"], v["slot"]))
    elif view == "attention":
        out = [v for v in out if v["flags"] and v["status"] != "cancelled"]
        out.sort(key=lambda v: (v["date"], v["slot"]))
    elif view == "done":
        out = [v for v in out if v["status"] == "completed"]
    elif view == "cancelled":
        out = [v for v in out if v["status"] == "cancelled"]
    return {"counts": counts, "visits": out[:200], "as_of": now_iso()}
