"""Tez concierge: member-only answers built from real account data + WhatsApp handoff. Never books or pays."""
import urllib.parse
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

tez_router = APIRouter(prefix="/api")

# ================================================================== TEZ CONCIERGE
TEZ_TOPICS = {
    "includes": "What does my membership include?",
    "visits": "Do I have a visit remaining?",
    "next": "When is my next booking?",
    "complimentary": "What complimentary services do I get?",
    "renewal": "When does my membership expire?",
    "how_to_book": "How do I book a visit?",
    "history": "Show my recent visits",
}


async def tez_member(user: dict) -> dict:
    m = await active_membership(user["id"])
    if not m or not m.get("concierge_enabled", True):
        raise HTTPException(403, "MEMBER_ONLY")
    return await membership_view(m)


def fmt_date(ds: str) -> str:
    return date.fromisoformat(ds).strftime("%a, %d %b %Y")


async def tez_answer(user: dict, mv: dict, topic: str) -> dict:
    first = user["name"].split()[0]
    plan = mv["plan_snapshot"]
    book = {"label": "Book a visit", "href": "/(tabs)/book"}
    today = today_ist().isoformat()
    upcoming = await db.bookings.find({"user_id": user["id"], "status": "confirmed", "date": {"$gte": today}}, {"_id": 0}) \
        .sort([("date", 1), ("slot", 1)]).to_list(5)
    svc = {s["id"]: s["name"] async for s in db.services.find({}, {"id": 1, "name": 1})}
    included = ", ".join(svc.get(i, "Service") for i in plan.get("included_service_ids", [])) or "your selected services"
    comp = plan.get("complimentary") or []
    simple = not plan.get("included_service_ids") and not mv.get("visits_total")
    perks = "; ".join(b.split(" — ")[0] for b in plan.get("benefits") or []) or "member prices and no platform fees"
    if simple and topic in ("includes", "visits"):
        text = (f"{first}, your {plan['name']} gives you {perks} on every booking, valid until {fmt_date(mv['end_date'])}. "
                "Book any service whenever you need it — member prices are applied automatically.")
        links = [book, {"label": "Open membership", "href": "/(tabs)/membership"}]
    elif topic == "includes":
        text = (f"{first}, your {plan['name']} includes {plan.get('visits_per_cycle', 1)} visit(s) of {included} every "
                f"{plan.get('duration_days', 30)} days.")
        if comp:
            text += " You also get " + ", ".join(c["name"] for c in comp) + " as complimentary benefits."
        if plan.get("benefits"):
            text += " Other perks: " + "; ".join(plan["benefits"]) + "."
        links = [{"label": "Open membership", "href": "/(tabs)/membership"}]
    elif topic == "visits":
        if mv["status"] == "paused":
            text, links = "Your membership is currently paused, so visits can't be booked right now. Our team can help resume it.", []
        elif mv["visits_remaining"] > 0:
            text = (f"Yes — you have {mv['visits_remaining']} of {mv['visits_total']} visit(s) left, valid until {fmt_date(mv['end_date'])}."
                    " You can check available slots in the booking section.")
            links = [book]
        else:
            text = f"You've used all {mv['visits_total']} visit(s) for this period. Your next visits arrive when your membership renews on {fmt_date(mv['end_date'])}."
            links = [{"label": "Renew membership", "href": "/(tabs)/membership"}]
    elif topic == "next":
        if upcoming:
            b = upcoming[0]
            text = f"Your next visit is {b['service_name']} on {fmt_date(b['date'])} at {b['slot']} (booking {b['code']})."
            links = [{"label": "View booking", "href": f"/bookings/{b['id']}"}]
        else:
            text = "You don't have a confirmed booking right now."
            text += " You have a visit available — pick a slot that suits you." if mv["visits_remaining"] > 0 else ""
            links = [book]
    elif topic == "complimentary":
        text = ("Your plan includes: " + "; ".join(f"{c['name']}" + (f" — {c['description']}" if c.get("description") else "") for c in comp) + "."
                if comp else "Your current plan doesn't include complimentary services.")
        text += " Message our team on WhatsApp to arrange it." if comp else ""
        links = []
    elif topic == "renewal":
        text = f"Your {plan['name']} is valid until {fmt_date(mv['end_date'])} ({max(mv['days_left'], 0)} days left)."
        if plan.get("renewal_rule"):
            text += " " + plan["renewal_rule"]
        links = [{"label": "Membership & renewal", "href": "/(tabs)/membership"}]
    elif topic == "how_to_book":
        text = ("I can't book for you, but it takes a minute: open the Services tab, choose the service, your household and a free slot. "
                + ("Covered visits are free; only add-ons are charged." if mv.get("visits_total") else "Your member price is applied automatically, with no platform fee."))
        links = [book]
    else:
        past = await db.bookings.find({"user_id": user["id"], "status": "completed"}, {"_id": 0}).sort("date", -1).to_list(3)
        text = ("Your recent visits: " + "; ".join(f"{b['service_name']} on {fmt_date(b['date'])}" for b in past) + "."
                if past else "You don't have completed visits yet.")
        links = [{"label": "All bookings", "href": "/bookings"}]
    return {"text": text, "links": links}


@tez_router.get("/tez/context")
async def tez_context(user: dict = Depends(current_user)):
    mv = await tez_member(user)
    s = await get_settings()
    msgs = await db.tez_messages.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(60)
    msgs.reverse()
    if not msgs:
        msgs = [{"id": "intro", "role": "tez", "text": f"Hi {user['name'].split()[0]}! {s['concierge_intro']}", "links": [], "created_at": now_iso()}]
    return {"membership": {k: mv[k] for k in ("plan_name", "visits_remaining", "visits_total", "end_date", "status", "days_left")},
            "topics": [{"id": k, "label": v} for k, v in TEZ_TOPICS.items()
                       if mv.get("visits_total") or k not in ("visits", "complimentary", "history")], "messages": msgs,
            "whatsapp_available": bool(s["whatsapp_number"]), "concierge_hours": s["concierge_hours"],
            "knowledge": s.get("knowledge", [])}


class TezAskIn(BaseModel):
    topic: Optional[str] = None
    text: Optional[str] = Field(default=None, max_length=1000)


@tez_router.post("/tez/message")
async def tez_message(body: TezAskIn, request: Request, user: dict = Depends(current_user)):
    rate_limit(request, f"tez:{user['id']}", 40, 600)
    mv = await tez_member(user)
    plan = await db.plans.find_one({"id": mv.get("plan_id")}, {"_id": 0, "tez_daily_limit": 1}) if mv.get("plan_id") else None
    cap = int((plan or {}).get("tez_daily_limit") or 0)      # 0 = unlimited; the admin sets it per plan
    if cap:
        since = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
        if await db.tez_messages.count_documents({"user_id": user["id"], "role": "user", "created_at": {"$gte": since}}) >= cap:
            raise HTTPException(429, f"You've used today's {cap} Tez message(s) on your plan. Tez is back tomorrow, or upgrade your plan for more.")
    s = await get_settings()
    if body.topic and body.topic in TEZ_TOPICS:
        q, ans, wa = TEZ_TOPICS[body.topic], await tez_answer(user, mv, body.topic), None
    elif body.text and body.text.strip():
        q = body.text.strip()
        ctx = [f"Customer: {user['name']} ({user['mobile']})", f"Plan: {mv['plan_name']}, {mv['visits_remaining']} visit(s) left, valid till {mv['end_date']}"]
        nb = await db.bookings.find_one({"user_id": user["id"], "status": "confirmed", "date": {"$gte": today_ist().isoformat()}},
                                        {"_id": 0, "code": 1, "date": 1, "slot": 1}, sort=[("date", 1)])
        if nb:
            ctx.append(f"Next booking: {nb['code']} on {nb['date']} {nb['slot']}")
        message = f"Hi TezHelp, {q}\n\n— " + "\n".join(ctx)
        if s["whatsapp_number"]:
            num = "".join(ch for ch in s["whatsapp_number"] if ch.isdigit())
            wa = f"https://wa.me/{num}?text={urllib.parse.quote(message)}"
            ans = {"text": "I've prepared your message with your membership details. Tap below to send it on WhatsApp — a TezHelp care specialist will reply there"
                           f" ({s['concierge_hours']}).", "links": []}
        else:
            wa = None
            ans = {"text": "Our WhatsApp concierge line isn't set up yet. Please reach us from Profile → Help & support.", "links": [{"label": "Help & support", "href": "/support"}]}
        await db.tez_handoffs.insert_one({"id": uid(), "user_id": user["id"], "customer_name": user["name"], "text": q, "created_at": now_iso()})
    else:
        raise HTTPException(400, "Type a message or pick a topic")
    t = now_iso()
    user_msg = {"id": uid(), "user_id": user["id"], "role": "user", "text": q, "links": [], "created_at": t}
    tez_msg = {"id": uid(), "user_id": user["id"], "role": "tez", "text": ans["text"], "links": ans["links"], "whatsapp_url": wa,
               "topic": body.topic, "created_at": now_iso()}
    await db.tez_messages.insert_many([dict(user_msg), dict(tez_msg)])
    return {"messages": [clean(user_msg), clean(tez_msg)]}


@tez_router.delete("/tez/messages")
async def tez_clear(user: dict = Depends(current_user)):
    await db.tez_messages.delete_many({"user_id": user["id"]})
    return {"ok": True}


