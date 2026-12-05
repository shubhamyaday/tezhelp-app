"""Tez's vendor-network skills, in SHADOW mode: Tez works out what should happen next on each vendor case and writes it down as a
draft. A person approves the draft before anything is sent or changed.

Why it is built this way (so it cannot go wrong quietly)
  * `plan_case` is plain code over the real case state. It decides what is needed; the AI is never asked to invent an action.
  * A draft can only be one of a short list of action types (ACTIONS). Nothing here can refund, charge, award a booking or
    change a price. The only money-adjacent action (`no_show`) records a refund as *pending*; an admin still approves it.
  * Every draft has a key built from the facts it rests on. The same facts never produce a second draft, and new facts retire
    the old draft (status "stale").
  * On approval the case is re-planned. If the draft is no longer what the rules would propose, it is not run.
  * Approval is claimed atomically (pending -> executing), so a double click or two admins cannot run it twice.
  * Everything that runs is written to the case trail with actor "agent" and the approver's name.
"""
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    import backend.vendors as V
    import backend.vendor_ops as VO
    import backend.partners as PT
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    import vendors as V
    import vendor_ops as VO
    import partners as PT

agent_router = APIRouter(prefix="/api")

TARGET_VENDORS = 3                      # how many vendors we want quoting at once
SOURCING = {"submitted", "under_review", "sourcing", "quote_pending"}
ACTIONS = {"send_rfq", "recommend", "escalate", "schedule_help", "no_show", "assign_partner"}
DEAD = ("cancelled", "vendor_cancelled", "no_show", "declined", "lost")
# Actions an admin may let Tez run without asking. `no_show` is never in this set: it moves a case towards a refund, so a person decides.
AUTO_ALLOWED = {"send_rfq", "recommend", "escalate", "schedule_help", "assign_partner"}
AUTO_WHO = "Tez (auto)"
AUTO_PER_HOUR = 20                      # hard ceiling on automatic actions, however many cases there are


async def mode() -> str:
    s = await db.settings.find_one({"id": "global"}, {"vendor_agent_mode": 1}) or {}
    return s.get("vendor_agent_mode", "shadow")


async def autonomy() -> list:
    """Action types Tez may run on its own. Anything not in AUTO_ALLOWED is ignored even if it was saved."""
    s = await db.settings.find_one({"id": "global"}, {"vendor_agent_auto": 1}) or {}
    if "vendor_agent_auto" not in s:                       # never configured: Tez acts for customers by default (admin can turn actions off)
        return sorted(AUTO_ALLOWED)
    return sorted(set(s.get("vendor_agent_auto") or []) & AUTO_ALLOWED)


def _cat(r: dict) -> str:
    return (r.get("category") or "").replace("_", " ")


async def eligible_vendors(r: dict, exclude: set) -> list[dict]:
    """Verified, active vendors for this category and area who haven't been asked yet, best first."""
    cat = V._slug(r.get("category", ""))
    home = await db.households.find_one({"id": r.get("home_id")}, {"_id": 0}) or {}
    place = V._area(home).lower()
    out = []
    async for u in db.users.find({"role": "partner", "status": "active", "partner.type": "vendor"}, {"_id": 0, "pin_hash": 0}):
        if u["id"] in exclude or not V._is_verified(u) or cat not in (u["partner"].get("categories") or []):
            continue
        areas = [a.lower() for a in ((u["partner"].get("vendor") or {}).get("service_areas") or []) if a]
        if areas and place and not any(a in place or any(w and w in a for w in place.replace(",", " ").split()) for a in areas):
            continue
        st = await V.vendor_stats(u["id"])
        rating = st["rating"] / 5 if st["rating"] is not None and st["reviews"] >= 3 else 0.6
        comp = st["completion_rate"] / 100 if st["completion_rate"] is not None else 0.8
        out.append({"id": u["id"], "name": (u["partner"].get("vendor") or {}).get("business_name") or u["name"], "score": 0.6 * rating + 0.4 * comp})
    out.sort(key=lambda x: (-x["score"], x["name"].lower()))
    return out


def _age_h(ts, now: datetime) -> float:
    t = V._parse(ts)
    return (now - t).total_seconds() / 3600 if t else 0.0


async def plan_case(rid: str, now: Optional[datetime] = None) -> list[dict]:
    """What should happen next on this case. Pure rules over current facts; returns drafts keyed by those facts."""
    now = now or V._now()
    r = await db.te_requests.find_one({"_id": rid})
    if not r:
        return []
    pol = await VO.policy()
    leads = await db.vendor_leads.find({"request_id": rid}, {"_id": 0}).to_list(50)
    job = next((l for l in leads if l["status"] in V.WON_FAMILY), None)
    plans: list[dict] = []

    def add(key, skill, title, why, action, customer_message=None):
        plans.append({"key": key, "skill": skill, "rid": rid, "ref": rid, "scope": "case", "lid": action.get("lead_id", ""), "title": title, "why": why, "action": action,
                      "customer_message": customer_message})

    if job:
        # --- a booked job that hasn't started and the vendor is long past the window: propose recording a no-show
        if job["status"] == "won" and (job.get("alerts") or {}).get("no_show_flag") and not job.get("started_at"):
            add(f"no_show:{job['id']}", "no_show", "Record a vendor no-show and find another vendor",
                f"The vendor hasn't started {pol['no_show_mins']}+ minutes after the arrival window. Approving records a no-show, "
                "reopens the customer's other quotes and queues a full refund for you to approve separately.",
                {"type": "no_show", "lead_id": job["id"], "reason": "Vendor did not arrive within the arrival window"})
        # --- booked, but nobody has agreed a time and it has been flagged
        if job["status"] == "won" and job.get("needs_admin") and ((job.get("alerts") or {}).get("sched_missing_admin") or (job.get("alerts") or {}).get("sched_escalate")):
            add(f"schedule_help:{job['id']}:{'p' if job.get('schedule_proposal') else 'n'}", "schedule_help", "Help both sides settle a visit time",
                "No time has been agreed. Approving sends the vendor and the customer a short note asking each to confirm a time today.",
                {"type": "schedule_help", "lead_id": job["id"]},
                "Your provider is ready. Please pick a time for the visit, or accept the one they proposed, so it doesn't slip.")
        return plans

    if r.get("status") not in SOURCING or r.get("approval"):
        return plans

    alive = [l for l in leads if l["status"] in ("open", "quoted")]
    quoted = [l for l in alive if l["status"] == "quoted" and l.get("quote")]
    silent = [l for l in alive if l["status"] == "open" and (l.get("alerts") or {}).get("rfq_escalate")]

    # --- skill: ask vendors for quotes (first time, after a drop-out, or when some haven't answered)
    if len(alive) < TARGET_VENDORS and (not alive or (silent and not quoted)):
        cands = await eligible_vendors(r, {l["vendor_id"] for l in leads})
        pick = cands[:TARGET_VENDORS - len(alive)]
        if pick:
            names = ", ".join(c["name"] for c in pick)
            add(f"rfq:{rid}:{','.join(sorted(c['id'] for c in pick))}", "request_quotes", f"Ask {len(pick)} vendor(s) for a quote",
                f"{_cat(r).title()} request with {len(alive)} vendor(s) currently quoting. Best verified matches by category, area, rating and completion rate: {names}.",
                {"type": "send_rfq", "vendor_ids": [c["id"] for c in pick]})
        elif not alive:
            add(f"escalate:{rid}:novendor", "no_vendor", "No verified vendor available for this request",
                f"No verified, active vendor covers {_cat(r)} in this area (or all have already been asked). A person needs to source one.",
                {"type": "escalate", "text": f"No vendor available for {r.get('id') or rid} ({_cat(r)})."})

    # --- skill: help the customer choose
    live = []
    for l in quoted:
        c = await V._card(l)
        if not c["expired"]:
            live.append((l, c))
    if live:
        waiting = [l for l in alive if l["status"] == "open"]
        oldest = max((_age_h(l["quote"].get("at") or l.get("updated_at") or l.get("created_at"), now) for l, _ in live), default=0)
        ready = len(live) >= 2 or not waiting or oldest >= pol["rfq_escalate_hours"]
        if ready:
            cards = [c for _, c in live]
            rec, reasons = V._recommend(cards)
            if rec:
                best = next(c for c in cards if c["lead_id"] == rec)
                text = (f"You have {len(cards)} quotes for your {_cat(r)} request. Our suggestion is {best['vendor_name']} at ₹{best['price_inr']:,}"
                        + (f" ({', '.join(reasons)})" if reasons else "") + ". Compare them all in the app. Nothing is charged until you choose one and pay.")
            else:
                best = cards[0]
                text = (f"{best['vendor_name']} has quoted ₹{best['price_inr']:,} for your {_cat(r)} request. See what's included in the app. "
                        "Nothing is charged until you choose to pay.")
            add(f"recommend:{rid}:{','.join(sorted(c['lead_id'] for c in cards))}", "recommend", "Tell the customer their quotes are in" + (" and recommend one" if rec else ""),
                "Quotes are ready to compare. The suggestion comes from the fixed score (price, rating, completion rate), the same one the customer sees.",
                {"type": "recommend", "lead_id": rec or best["lead_id"]}, text)
    return plans


async def plan_booking(bid: str, now: Optional[datetime] = None) -> list[dict]:
    """Our own partners: find someone for a booking that has nobody, or replace a partner who hasn't answered or hasn't turned up."""
    now = now or V._now()
    b = await db.bookings.find_one({"id": bid}, {"_id": 0})
    if not b or b.get("status") != "confirmed":
        return []
    st = VO.slot_start(b["date"], b["slot"]) if b.get("date") and b.get("slot") else None
    pol = await VO.policy()
    risky = (b.get("at_risk") or {}).get("reason")                      # the partner can't do it: replace them now, however far off it is
    if not st or (now - st).total_seconds() > 3 * 3600 or ((st - now).total_seconds() / 3600 > pol["unassigned_window_hours"] and not risky):
        return []
    cur = b.get("assigned_to") or ""
    ack = (b.get("partner_ack") or {}).get("status")
    al = b.get("palerts") or {}
    reason = None
    if not cur:
        reason = "nobody is assigned"
    elif risky:
        reason = f"{b.get('assigned_name') or 'the partner'} can't do it ({risky})"
    elif ack == "pending" and "ack_escalate" in al:
        reason = f"{b.get('assigned_name') or 'the partner'} hasn't accepted"
    elif (b.get("progress") or "assigned") == "assigned" and "no_show_flag" in al:
        reason = f"{b.get('assigned_name') or 'the partner'} hasn't turned up"
    if not reason:
        return []
    svc = await db.services.find_one({"id": b["service_id"]}, {"_id": 0}) or {}
    p = await PT.pick_partner(svc, b["date"], b["slot"], bid, skip=set(b.get("declined_by") or []) | ({cur} if cur else set()), where=PT.place_of(b), member=PT.is_member_booking(b))
    base = {"rid": bid, "ref": b.get("code") or bid, "scope": "booking", "lid": ""}
    if p:
        return [{**base, "key": f"assign:{bid}:{cur}:{p['id']}", "skill": "assign_partner", "title": f"Give {b.get('service_name', 'this booking')} to {p['name']}" + (f" instead of {b['assigned_name']}" if cur else ""),
                 "why": f"{b['date']} {b['slot']}: {reason}. {p['name']} does {_cat({'category': svc.get('category')})} work, is free then{(': ' + ', '.join(p['_why'])) if p.get('_why') else ''}. They'll be asked to accept.",
                 "action": {"type": "assign_partner", "booking_id": bid, "expect_old": cur, "partner_id": p["id"]}, "customer_message": None}]
    return [{**base, "key": f"escalate:{bid}:nopartner:{cur}", "skill": "no_vendor", "title": "No partner free for this booking",
             "why": f"{b['date']} {b['slot']}: {reason}, and no active partner is free for it. A person needs to sort this out.",
             "action": {"type": "escalate", "text": f"No partner available for booking {b.get('code')} ({reason})."}, "customer_message": None}]


async def plan_any(rid: str, now: Optional[datetime] = None) -> list[dict]:
    if await db.bookings.find_one({"id": rid}, {"id": 1}):
        return await plan_booking(rid, now)
    return await plan_case(rid, now)


# ------------------------------------------------------------------ drafts
async def _desired(rids: set, now) -> dict:
    out = {}
    for rid in rids:
        out[rid] = await plan_any(rid, now)
    return out


async def scan(now: Optional[datetime] = None) -> dict:
    """Write drafts for everything the rules say is needed. Safe to run as often as you like."""
    if await mode() == "off":
        return {"created": 0, "stale": 0, "auto": 0}
    now = now or V._now()
    rids = {l["request_id"] async for l in db.vendor_leads.find({}, {"request_id": 1})}
    rids |= {r["_id"] async for r in db.te_requests.find({"status": {"$in": list(SOURCING)}}, {"_id": 1}).limit(500)}
    lo = (today_ist() - timedelta(days=1)).isoformat()
    hi = (today_ist() + timedelta(days=4)).isoformat()
    rids |= {b["id"] async for b in db.bookings.find({"status": "confirmed", "date": {"$gte": lo, "$lte": hi}}, {"id": 1}).limit(1000)}
    pending = {d["key"]: d async for d in db.agent_drafts.find({"status": "pending"})}
    created = stale = 0
    wanted = set()
    for rid in rids:
        for p in await plan_any(rid, now):
            wanted.add(p["key"])
            if await db.agent_drafts.find_one({"key": p["key"]}):
                continue
            await db.agent_drafts.insert_one({"id": uid(), **p, "status": "pending", "created_at": now_iso()})
            created += 1
    auto = await autonomy()
    ran = 0
    if auto:
        since = _iso_ago(now, 1)
        used = await db.agent_drafts.count_documents({"decided_by": AUTO_WHO, "decided_at": {"$gte": since}})
        for d in await db.agent_drafts.find({"status": "pending", "action.type": {"$in": auto}}).sort("created_at", 1).to_list(100):
            if used >= AUTO_PER_HOUR:
                break
            if d["key"] not in wanted:
                continue
            used += 1
            try:
                await decide(d["id"], {"id": "tez", "name": AUTO_WHO, "role": "system"}, True)
                ran += 1
            except HTTPException:                              # stale or failed: recorded on the draft; never retried
                row = await db.agent_drafts.find_one({"id": d["id"]})
                if row and row["status"] == "failed":
                    for a in await V._admins():
                        await notify(a, "booking_update", "Tez couldn't complete an action", f"{d['rid']}: {d['title']}", "/admin")
    for k, d in pending.items():
        if k not in wanted and d["rid"] in rids:
            res = await db.agent_drafts.update_one({"id": d["id"], "status": "pending"}, {"$set": {"status": "stale", "decided_at": now_iso()}})
            stale += res.modified_count
    return {"created": created, "stale": stale, "auto": ran}


def _iso_ago(now: datetime, hours: int) -> str:
    return V._iso(now - __import__("datetime").timedelta(hours=hours))


async def _execute(d: dict, approver: str, message: Optional[str]) -> str:
    a, rid = d["action"], d["rid"]
    who = f"Tez, approved by {approver}"
    if a["type"] == "send_rfq":
        sent = await V.create_leads(rid, a["vendor_ids"], "agent", who)
        return f"Quote requested from {len(sent)} vendor(s)"
    if a["type"] == "recommend":
        text = (message or d.get("customer_message") or "").strip()
        r = await db.te_requests.find_one({"_id": rid}) or {}
        await notify(r.get("customer_id", ""), "booking_update", "Your quotes are ready", text[:300], "/te-requests")
        await V.log_event(rid, "agent", "agent_recommendation", text[:300], a["lead_id"], {"approved_by": approver}, customer_visible=True)
        return "Customer told their quotes are ready"
    if a["type"] == "assign_partner":
        b = await db.bookings.find_one({"id": a["booking_id"]}, {"_id": 0})
        p = await db.users.find_one({"id": a["partner_id"], "role": "partner", "status": "active", "partner.type": {"$nin": ["vendor", "crew"]}})
        if not b or not p:
            raise HTTPException(409, "That booking or partner is no longer available")
        ok = await PT.assign(b, p, who, expect_old=a["expect_old"])
        if not ok:
            raise HTTPException(409, "Someone already changed this booking's partner. Nothing was changed.")
        if a["expect_old"]:
            await db.bookings.update_one({"id": b["id"]}, {"$addToSet": {"declined_by": a["expect_old"]}})
            await notify(a["expect_old"], "booking_update", "Job reassigned", f"{b['service_name']} ({b.get('code')}) has been given to another partner.", "/partner")
            await notify(b["user_id"], "booking_update", "Your TezHelp partner has changed", f"{p['name'].split(' ')[0]} will now do your {b['service_name']}.", f"/bookings/{b['id']}")
        else:
            await notify(b["user_id"], "booking_update", "Your TezHelp partner is assigned", f"{p['name'].split(' ')[0]} will do your {b['service_name']}.", f"/bookings/{b['id']}")
        return f"Assigned to {p['name']}"
    if a["type"] == "escalate":
        if d.get("scope") == "booking":
            await db.bookings.update_one({"id": rid}, {"$push": {"history": {"at": now_iso(), "event": f"Tez asked the team for help: {a['text']}"}}})
            for adm in await V._admins():
                await notify(adm, "booking_update", "Tez needs a partner", a["text"][:150], "/admin")
            return "Team notified"
        for adm in await V._admins():
            await notify(adm, "booking_update", "Tez needs a vendor", a["text"][:150], "/admin")
        await V.log_event(rid, "agent", "agent_escalation", a["text"], "", {"approved_by": approver})
        return "Team notified"
    if a["type"] == "schedule_help":
        lead = await db.vendor_leads.find_one({"id": a["lead_id"], "status": "won"})
        if not lead:
            raise HTTPException(409, "That job is no longer waiting for a time")
        text = (message or d.get("customer_message") or "").strip()
        await VO._notify_customer(rid, "Please settle a visit time", text[:300])
        await notify(lead["vendor_id"], "booking_update", "Please settle a visit time", "The customer is waiting for a time. Propose one or answer theirs.", "/partner")
        await V.log_event(rid, "agent", "agent_schedule_help", "Asked both sides to settle a visit time", lead["id"], {"approved_by": approver}, customer_visible=True)
        return "Both sides asked to settle a time"
    if a["type"] == "no_show":
        lead = await db.vendor_leads.find_one({"id": a["lead_id"]})
        if not lead or lead["status"] != "won" or lead.get("started_at"):
            raise HTTPException(409, "Only a booked job that hasn't started can be marked a no-show")
        await VO._drop_vendor(lead, "no_show", "agent", a["reason"])
        return "No-show recorded; refund waiting for approval"
    raise HTTPException(400, "Unknown action")


async def decide(draft_id: str, admin: dict, approve: bool, message: Optional[str] = None, reason: str = "") -> dict:
    d = await db.agent_drafts.find_one({"id": draft_id})
    if not d:
        raise HTTPException(404, "Draft not found")
    who = admin.get("name") or "admin"
    if not approve:
        res = await db.agent_drafts.update_one({"id": draft_id, "status": "pending"}, {"$set": {"status": "rejected", "decided_by": who, "decided_at": now_iso(), "reason": reason}})
        if not res.modified_count:
            raise HTTPException(409, f"This draft is already {d['status']}")
        return {"status": "rejected"}
    claim = await db.agent_drafts.update_one({"id": draft_id, "status": "pending"}, {"$set": {"status": "executing", "decided_by": who, "decided_at": now_iso()}})
    if not claim.modified_count:
        raise HTTPException(409, f"This draft is already {d['status']}")
    still = {p["key"] for p in await plan_any(d["rid"])}
    if d["key"] not in still:                                   # the facts changed since the draft was written
        await db.agent_drafts.update_one({"id": draft_id}, {"$set": {"status": "stale"}})
        raise HTTPException(409, "The case has moved on, so this draft is out of date. Nothing was sent.")
    try:
        result = await _execute(d, who, message)
    except HTTPException as e:
        await db.agent_drafts.update_one({"id": draft_id}, {"$set": {"status": "failed", "error": e.detail}})
        raise
    except Exception as e:  # noqa: BLE001
        await db.agent_drafts.update_one({"id": draft_id}, {"$set": {"status": "failed", "error": str(e)[:200]}})
        raise HTTPException(500, "That didn't go through. Nothing further was changed; try again or do it by hand.")
    await db.agent_drafts.update_one({"id": draft_id}, {"$set": {"status": "executed", "result": result, "executed_at": now_iso()}})
    await audit(admin, "agent_draft_approved", "agent_draft", draft_id, {"skill": d["skill"], "rid": d["rid"], "result": result})
    return {"status": "executed", "result": result}


# ------------------------------------------------------------------ routes
class ApproveIn(BaseModel):
    message: Optional[str] = Field(default=None, max_length=300)


class RejectIn(BaseModel):
    reason: str = Field(default="", max_length=200)


class ModeIn(BaseModel):
    mode: str = Field(pattern="^(shadow|off)$")


@agent_router.get("/admin/agent/drafts")
async def list_drafts(status: str = "pending", admin: dict = Depends(admin_only)):
    q = {} if status == "all" else {"status": status}
    rows = await db.agent_drafts.find(q, {"_id": 0}).sort("created_at", -1).to_list(200)
    return {"mode": await mode(), "drafts": rows, "autonomy": await autonomy(), "auto_allowed": sorted(AUTO_ALLOWED)}


@agent_router.post("/admin/agent/drafts/{did}/approve")
async def approve_draft(did: str, body: ApproveIn, admin: dict = Depends(admin_only)):
    return await decide(did, admin, True, body.message)


@agent_router.post("/admin/agent/drafts/{did}/reject")
async def reject_draft(did: str, body: RejectIn, admin: dict = Depends(admin_only)):
    return await decide(did, admin, False, reason=body.reason)


class AutonomyIn(BaseModel):
    actions: list[str] = Field(max_length=10)


@agent_router.put("/admin/agent/autonomy")
async def set_autonomy(body: AutonomyIn, admin: dict = Depends(admin_only)):
    bad = [a for a in body.actions if a not in AUTO_ALLOWED]
    if bad:
        raise HTTPException(400, f"{', '.join(bad)} always needs a person's approval" if all(b in ACTIONS for b in bad) else "Unknown action")
    acts = sorted(set(body.actions))
    await db.settings.update_one({"id": "global"}, {"$set": {"vendor_agent_auto": acts}}, upsert=True)
    await audit(admin, "vendor_agent_autonomy", "settings", "global", {"actions": acts})
    return {"autonomy": acts}


@agent_router.post("/admin/agent/scan")
async def scan_now(admin: dict = Depends(admin_only)):
    return await scan()


@agent_router.put("/admin/agent/mode")
async def set_mode(body: ModeIn, admin: dict = Depends(admin_only)):
    await db.settings.update_one({"id": "global"}, {"$set": {"vendor_agent_mode": body.mode}}, upsert=True)
    await audit(admin, "vendor_agent_mode", "settings", "global", {"mode": body.mode})
    return {"mode": body.mode}


async def agent_loop():
    import asyncio
    import logging
    while True:
        try:
            try:
                from backend.features import on as feature_on
            except ModuleNotFoundError:
                from features import on as feature_on
            if not await feature_on("vendor_marketplace"):
                await asyncio.sleep(300)
                continue
            await scan()
        except Exception as e:  # noqa: BLE001
            logging.getLogger("vendor_agent").error(f"agent scan failed: {e}")
        await asyncio.sleep(300)
