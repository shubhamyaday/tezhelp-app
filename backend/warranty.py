"""24-hour re-do warranty on vendor jobs. When the customer says something is wrong, Tez works through it first: it asks what the problem is,
suggests what usually fixes it, and asks whether that worked. Only if the problem is still there does a free warranty visit get created for the vendor,
already scheduled. A second claim on the same job goes to a TezHelp admin instead of being booked automatically."""
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    import backend.vendors as V
    import backend.vendor_ops as O
except ModuleNotFoundError:
    from core import *  # noqa
    import vendors as V
    import vendor_ops as O
try:
    from backend import llm
except ModuleNotFoundError:
    import llm

warranty_router = APIRouter(prefix="/api")
AUTO_VISITS = 1       # automatic warranty visits per job; anything beyond goes to admin

GENERIC = [("not_finished", "The work isn't finished", ["Check whether every item you agreed on was covered. Anything missing can be done on the visit."]),
           ("not_working", "It still doesn't work", ["Switch it off, wait a minute and try again.", "Check nothing else (power, water supply, remote batteries) is the cause."]),
           ("mess", "Mess or damage was left", ["Take a photo of the area so the provider knows what to bring."]),
           ("other", "Something else", [])]
ISSUES: dict[str, list] = {
    "plumbing": [("leak", "It is still leaking", ["Close the nearby tap or valve and wipe the joint dry. If water appears again within a minute at the same spot, it needs a re-visit.", "Slow drips at a joint sometimes stop once a new seal settles. Check again after 15 minutes."]),
                 ("low_flow", "Water flow is weak", ["Open the tap fully and clean the aerator or shower head with a toothbrush.", "Check the main valve is fully open."]),
                 ("blocked", "A drain is still blocked", ["Run hot water for two minutes.", "Don't use chemical cleaners. They can damage the new work."]), *GENERIC[2:]],
    "electrical": [("no_power", "No power at the point", ["Check the MCB or switch for that circuit has not tripped. Reset it once.", "Try another appliance at the same point to rule out the appliance."]),
                   ("tripping", "The MCB keeps tripping", ["Unplug everything on that circuit and reset once. If it trips with nothing connected, it needs a re-visit. Do not keep resetting it."]),
                   ("loose", "A fitting is loose or sparking", ["Switch the circuit off at the MCB straight away and leave it off until the provider checks it."]), *GENERIC[2:]],
    "ac_repair": [("not_cooling", "AC is not cooling", ["Set to Cool, 24°C, fan on high. Wait 15 minutes with doors and windows closed.", "Check the filter is clean and in place."]),
                  ("water_leak", "Water is leaking from the AC", ["Check the drain pipe outlet is not kinked or blocked, and the unit is level."]),
                  ("noise", "Strange noise", ["Switch it off for five minutes, then restart. Check nothing is touching the indoor or outdoor unit."]), *GENERIC[2:]],
    "appliance_repair": [("not_starting", "It won't start", ["Check the plug, socket and the door or lid being fully shut."]), ("not_working", "It starts but doesn't work properly", ["Run it once empty, then once with a normal load."]),
                         ("noise", "Strange noise", ["Check the load is balanced and nothing is stuck. Switch it off if the noise is loud."]), *GENERIC[2:]],
    "painting": [("patchy", "The paint looks patchy", ["Look at it in daylight. Fresh paint can look uneven until it has fully dried, which takes about 24 hours."]), ("peeling", "Paint is peeling or bubbling", ["Don't pick at it. Take a photo so the provider can bring the right repair material."]),
                 ("smell", "Strong smell", ["Open windows and keep the room ventilated for a day or two."]), *GENERIC[2:]],
}


def _issues(category: str) -> list:
    return ISSUES.get((category or "").lower(), GENERIC)


async def window(lead: dict) -> dict:
    done = V._parse(lead.get("done_at"))
    if lead["status"] not in ("work_done", "confirmed") or not done:
        return {"open": False, "hours_left": 0}
    left = (done + timedelta(hours=V.REDO_HOURS) - V._now()).total_seconds() / 3600
    return {"open": left > 0, "hours_left": round(max(left, 0), 1)}


def next_slot(now_ist: datetime) -> tuple[str, str]:
    """Earliest sensible visit: at least four hours ahead, between 09:00 and 17:00, otherwise 10:00 the next morning."""
    t = (now_ist + timedelta(hours=4)).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    if t.hour < 9:
        t = t.replace(hour=10)
    elif t.hour >= 17:
        t = (t + timedelta(days=1)).replace(hour=10)
    return t.date().isoformat(), t.strftime("%H:%M")


async def escalate(lead: dict, reason: str, via: str) -> dict:
    """Turn an unresolved claim into the warranty visit: status, crew, schedule, notifications. Idempotent on the status flip."""
    rid = lead["request_id"]
    auto = int(lead.get("redo_count", 0)) < AUTO_VISITS
    sched = None
    if auto:
        d, t = next_slot(datetime.now(IST))
        sched = O.sched_doc(d, t, (await O.policy())["arrival_window_mins"], "system")
    upd = {"status": "redo_requested", "redo_reason": reason, "redo_at": now_iso(), "warranty.status": "escalated", "warranty.escalated_at": now_iso(), "warranty.via": via,
           "needs_admin": not auto}
    if sched:
        upd.update({"schedule": sched, "alerts": {}, "progress": "assigned" if lead.get("crew_id") else lead.get("progress")})
    res = await db.vendor_leads.update_one({"id": lead["id"], "status": {"$in": ["work_done", "confirmed"]}}, {"$set": upd, "$unset": {"schedule_proposal": ""}, "$inc": {"redo_count": 1}})
    if not res.modified_count:
        raise HTTPException(409, "A warranty visit is already being arranged")
    await V._te_sync(rid, "in_progress", "Warranty visit being arranged")
    when = O._label(sched) if sched else None
    if sched:
        await db.te_requests.update_one({"_id": rid}, {"$set": {"scheduled_for": when}})
    await V.log_event(rid, "system", "warranty_visit", f"Warranty visit created{' for ' + when if when else ', waiting for TezHelp to schedule'}: {reason[:120]}", lead["id"], customer_visible=True)
    who = [lead["vendor_id"]] + ([lead["crew_id"]] if lead.get("crew_id") else [])
    for w in who:
        await notify(w, "booking_update", "Free warranty visit", f"The customer reported a problem that Tez couldn't resolve: {reason[:100]}." + (f" Visit set for {when}." if when else ""), "/partner")
    if not auto:
        for a in await V._admins():
            await notify(a, "booking_update", "Second warranty claim", f"{rid}: the customer reports another problem. Please arrange it.", "/admin")
    await O._notify_customer(rid, "Warranty visit arranged" if auto else "We're arranging your warranty visit", f"Free re-visit {when}." if when else "TezHelp will confirm a time shortly.")
    return {"scheduled": when, "needs_admin": not auto}


class StartIn(BaseModel):
    issue: str = Field(min_length=2, max_length=30)
    details: str = Field(default="", max_length=400)


class AnswerIn(BaseModel):
    fixed: bool
    details: str = Field(default="", max_length=400)


async def _job(lid: str, user: dict) -> dict:
    lead = await V._my_job(lid, user)
    return lead


@warranty_router.get("/te/jobs/{lid}/warranty")
async def info(lid: str, user: dict = Depends(current_user)):
    lead = await _job(lid, user)
    r = await db.te_requests.find_one({"_id": lead["request_id"]}, {"category": 1}) or {}
    w = lead.get("warranty") or {}
    return {"window": await window(lead), "issues": [{"code": c, "label": l} for c, l, _ in _issues(r.get("category"))], "state": w.get("status"), "issue_label": w.get("issue_label"), "tips": w.get("tips", []),
            "scheduled_for": O._label(lead["schedule"]) if lead.get("schedule") and lead["status"] == "redo_requested" else None, "hours": V.REDO_HOURS}


@warranty_router.post("/te/jobs/{lid}/warranty/start")
async def start(lid: str, body: StartIn, user: dict = Depends(current_user)):
    lead = await _job(lid, user)
    if not (await window(lead))["open"]:
        raise HTTPException(410, f"The {V.REDO_HOURS}-hour warranty window has ended. Please contact TezHelp.")
    if lead["status"] == "redo_requested" or (lead.get("warranty") or {}).get("status") == "escalated":
        raise HTTPException(409, "A warranty visit is already arranged")
    r = await db.te_requests.find_one({"_id": lead["request_id"]}, {"category": 1}) or {}
    pick = next((i for i in _issues(r.get("category")) if i[0] == body.issue), None)
    if not pick:
        raise HTTPException(400, "Choose one of the listed problems")
    tips = list(pick[2])
    if body.details.strip():
        extra = await llm.note(llm.TIP_SYSTEM, f"Service: {(r.get('category') or 'home service').replace('_', ' ')}. Problem: {pick[1]}. Customer says: {body.details.strip()}", 120, feature="warranty", user_id=lead.get("customer_id") or user["id"])
        if extra:
            tips.append(extra)
    w = {"status": "triage", "started_at": now_iso(), "issue": pick[0], "issue_label": pick[1], "details": body.details.strip(), "tips": tips}
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"warranty": w}})
    await V.log_event(lead["request_id"], "customer", "warranty_claim", f"Customer reported: {pick[1]}" + (f" ({body.details.strip()[:80]})" if body.details.strip() else ""), lid, customer_visible=True)
    return {"state": "triage", "issue_label": pick[1], "tips": tips, "question": "Did that sort it out?" if tips else "Thanks. Tez has noted this and will arrange a free re-visit.", "can_skip": not tips}


@warranty_router.post("/te/jobs/{lid}/warranty/answer")
async def answer(lid: str, body: AnswerIn, user: dict = Depends(current_user)):
    lead = await _job(lid, user)
    w = lead.get("warranty") or {}
    if w.get("status") != "triage":
        raise HTTPException(409, "Tell Tez what's wrong first")
    if body.fixed:
        await db.vendor_leads.update_one({"id": lid}, {"$set": {"warranty.status": "resolved", "warranty.resolved_at": now_iso()}})
        await V.log_event(lead["request_id"], "customer", "warranty_resolved", f"Sorted by Tez's suggestion: {w.get('issue_label')}", lid, customer_visible=True)
        return {"state": "resolved", "message": "Glad that's sorted. You can still raise it again until the window ends."}
    started = V._parse(w.get("started_at"))
    if not (await window(lead))["open"] and not (started and started + timedelta(hours=V.REDO_HOURS) > V._now() and lead["status"] in ("work_done", "confirmed") and (V._parse(lead.get("done_at")) or V._now()) + timedelta(hours=V.REDO_HOURS) > started):
        raise HTTPException(410, "The warranty window has ended. Please contact TezHelp.")
    reason = f"{w.get('issue_label')}" + (f": {(body.details or w.get('details') or '').strip()}" if (body.details or w.get("details")) else "") + " (tips tried, still not fixed)"
    return {"state": "escalated", **(await escalate(lead, reason, "tez"))}
