"""Operations centre for TezHelp admins: one place to see every Tez request and vendor job.

It answers four questions, all computed from the real records (nothing here changes a case):
  * needs_you   : what only a person can decide right now, most urgent first.
  * cases       : every active case, who it is waiting on (vendor, customer, Tez, you) and since when, against the service standards.
  * agent       : what Tez did on its own, what it is allowed to do, and what it is waiting for you to approve.
  * readiness   : what Tez needs from the admin to work faster (vendor coverage, verification, working hours, autonomy).
Service standards (the timers Tez and the job loop work to) are read and changed here; they are the same values vendor_ops uses.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    import backend.vendors as V
    import backend.vendor_ops as VO
    import backend.vendor_agent as VA
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    import vendors as V
    import vendor_ops as VO
    import vendor_agent as VA

center_router = APIRouter(prefix="/api/admin/ops")

CLOSED = {"cancelled", "unable_to_fulfill", "closed", "resolved", "completed"}
CUSTOMER_SLOW_HOURS = 24          # quotes are in and the customer hasn't chosen: shown as slow (Tez does not nudge on a timer)

# key, label, help, unit, min, max
STANDARDS = [
    ("rfq_remind_hours", "Remind a vendor who hasn't quoted", "Tez reminds the vendor after this long.", "hours", 1, 48),
    ("rfq_escalate_hours", "Flag a silent vendor to you", "You get a flag, and Tez tries other vendors.", "hours", 1, 72),
    ("schedule_reply_hours", "Nudge when a visit time is unanswered", "Both sides get a reminder to settle a time.", "hours", 1, 72),
    ("schedule_escalate_hours", "Flag a job with no agreed time", "You get a flag after this long.", "hours", 2, 168),
    ("arrival_window_mins", "Arrival window", "How long the vendor has to arrive after the agreed time.", "minutes", 30, 360),
    ("late_ping_mins", "Ping a late vendor", "Vendor is pinged this long after the window starts.", "minutes", 5, 120),
    ("late_escalate_mins", "Flag a late vendor to you", "You get a flag after this long.", "minutes", 10, 240),
    ("no_show_mins", "Treat as a no-show after", "Tez suggests recording a no-show. You approve it.", "minutes", 15, 360),
    ("auto_confirm_hours", "Confirm the work if the customer is silent", "Work is marked confirmed after this long.", "hours", 6, 168),
    ("free_cancel_hours", "Free cancellation until", "Hours before the visit.", "hours", 1, 168),
    ("late_cancel_fee_pct", "Late cancellation fee", "Share of the price kept on a late cancel.", "%", 0, 100),
]
STANDARD_KEYS = {s[0]: s for s in STANDARDS}


def _dt(x):
    """A timestamp as an aware datetime. Requests store real datetimes, vendor records store ISO strings."""
    if isinstance(x, datetime):
        return x if x.tzinfo else x.replace(tzinfo=timezone.utc)
    t = V._parse(x) if isinstance(x, str) else None
    return t if (t is None or t.tzinfo) else t.replace(tzinfo=timezone.utc)


def _h(ts, now) -> float:
    t = _dt(ts)
    return round(max(0.0, (now - t).total_seconds() / 3600), 1) if t else 0.0


def _when(s: Optional[dict]) -> str:
    if not s:
        return ""
    try:
        return VO._label(s)
    except Exception:  # noqa: BLE001
        return ""


def _classify(r: dict, leads: list[dict], pol: dict, now, auto: list, has_draft: bool) -> dict:
    """Where a case stands, who it is waiting on, since when, and whether that is later than the standard."""
    st = r.get("status", "")
    job = next((l for l in leads if l["status"] in V.WON_FAMILY), None)
    alive = [l for l in leads if l["status"] in ("open", "quoted")]
    quoted = [l for l in alive if l["status"] == "quoted" and l.get("quote")]
    out = {"stage": "new", "who": "you", "since": r.get("updated_at") or r.get("created_at"), "note": "", "late": False}

    if job:
        s, al = job["status"], job.get("alerts") or {}
        if s == "won":
            sched = job.get("schedule")
            if "no_show_flag" in al:
                return {**out, "stage": "booked", "who": "you", "since": (sched or {}).get("end_at"), "note": "The vendor hasn't turned up", "late": True}
            if sched:
                end = _dt(sched.get("end_at"))
                late = bool(end and now > end)
                return {**out, "stage": "booked", "who": "vendor", "since": job.get("awarded_at"), "note": f"Visit {_when(sched)}" + (". Arrival window has passed." if late else ""), "late": late}
            prop = job.get("schedule_proposal")
            who = "customer" if (prop and prop.get("by") == "vendor") else "vendor" if prop else "customer"
            age = _h(job.get("awarded_at"), now)
            return {**out, "stage": "booked", "who": who, "since": job.get("awarded_at"), "note": "Waiting to agree a visit time",
                    "late": age >= pol["schedule_reply_hours"]}
        if s == "started":
            return {**out, "stage": "progress", "who": "vendor", "since": job.get("started_at"), "note": "Work under way"}
        if s == "work_done":
            age = _h(job.get("done_at"), now)
            return {**out, "stage": "confirm", "who": "customer", "since": job.get("done_at"), "note": "Waiting for the customer to confirm",
                    "late": age >= pol["auto_confirm_hours"]}
        if s == "redo_requested":
            return {**out, "stage": "problem", "who": "vendor", "since": job.get("redo_at"), "note": "Customer asked for a re-do", "late": _h(job.get("redo_at"), now) >= 24}
        return {**out, "stage": "done", "who": "none", "note": "Completed"}

    if st in ("issue_reported", "resolution_in_progress"):
        return {**out, "stage": "problem", "who": "you", "note": "Customer reported a problem"}
    if st == "clarification_required":
        return {**out, "stage": "new", "who": "customer", "note": "Waiting for the customer's reply"}
    if st in ("awaiting_customer_approval", "payment_pending", "approved") and not quoted:
        return {**out, "stage": "quotes", "who": "customer", "note": "Waiting for the customer to approve or pay",
                "late": _h(r.get("updated_at"), now) >= CUSTOMER_SLOW_HOURS}
    if st in ("confirmed", "scheduled"):
        return {**out, "stage": "booked", "who": "team", "note": "Booked, with TezHelp's own team"}
    if st == "in_progress":
        return {**out, "stage": "progress", "who": "team", "note": "Work under way"}
    if st == "proposal_ready":
        return {**out, "stage": "quotes", "who": "you", "note": "A proposal is ready to publish to the customer"}

    if quoted:
        newest = max((_h((l["quote"] or {}).get("at") or l.get("updated_at"), now) for l in quoted), default=0.0)
        oldest_q = min((_h((l["quote"] or {}).get("at") or l.get("updated_at"), now) for l in quoted), default=0.0)
        return {**out, "stage": "quotes", "who": "customer", "since": (quoted[0].get("quote") or {}).get("at"), "note": f"{len(quoted)} quote(s) in. Waiting for the customer to choose",
                "late": oldest_q >= CUSTOMER_SLOW_HOURS and newest >= 0}
    if alive:
        oldest = max(_h(l.get("created_at"), now) for l in alive)
        return {**out, "stage": "sourcing", "who": "vendor", "since": min((l.get("created_at") for l in alive if l.get("created_at")), default=None),
                "note": f"Waiting for {len(alive)} vendor(s) to quote", "late": oldest >= pol["rfq_remind_hours"]}
    # nothing out to vendors yet
    ago = _h(r.get("created_at"), now)
    if has_draft:
        return {**out, "stage": "sourcing", "who": "you", "note": "Tez has suggested a next step. Waiting for your approval.", "late": ago >= 1}
    if "send_rfq" in auto and st in VA.SOURCING:
        return {**out, "stage": "sourcing", "who": "tez", "note": "Tez will ask vendors on its next check", "late": ago >= 1}
    return {**out, "stage": "new", "who": "you", "note": "Nobody has picked this up yet", "late": ago >= 1}


async def build_summary(now=None) -> dict:
    now = now or V._now()
    pol = await VO.policy()
    mode = await VA.mode()
    auto = await VA.autonomy()
    users: dict = {}

    async def cust(cid):
        if cid not in users:
            users[cid] = await db.users.find_one({"id": cid}, {"_id": 0, "name": 1, "mobile": 1}) or {}
        return users[cid]

    reqs = await db.te_requests.find({"status": {"$nin": list(CLOSED)}}).sort("created_at", 1).limit(500).to_list(500)
    rids = [r["_id"] for r in reqs]
    leads_by: dict = {}
    async for l in db.vendor_leads.find({"request_id": {"$in": rids}}, {"_id": 0}):
        leads_by.setdefault(l["request_id"], []).append(l)
    drafts = await db.agent_drafts.find({"status": "pending"}, {"_id": 0}).sort("created_at", 1).to_list(200)
    drafts_by: dict = {}
    for d in drafts:
        drafts_by.setdefault(d["rid"], []).append(d)

    cases, needs = [], []

    def need(key, kind, priority, title, why, **kw):
        needs.append({"key": key, "kind": kind, "priority": priority, "title": title, "why": why, **kw})

    for r in reqs:
        rid = r["_id"]
        leads = leads_by.get(rid, [])
        c = _classify(r, leads, pol, now, auto, bool(drafts_by.get(rid)))
        who_name = (await cust(r.get("customer_id"))).get("name") or "Customer"
        job = next((l for l in leads if l["status"] in V.WON_FAMILY), None)
        vendor_name = (r.get("provider") or {}).get("name") if job else None
        case = {"request_id": rid, "category": r.get("category"), "description": (r.get("description") or "")[:120], "customer": who_name, "urgent": r.get("urgency") == "urgent",
                "status": r.get("status"), "vendor": vendor_name, "quotes": sum(1 for l in leads if l["status"] == "quoted"), "vendors": len(leads),
                "stage": c["stage"], "who": c["who"], "since_h": _h(c["since"], now) if c["since"] else 0.0, "note": c["note"], "late": c["late"], "has_vendor_flow": bool(leads)}
        cases.append(case)

        base = {"rid": rid, "customer": who_name, "category": r.get("category"), "urgent": case["urgent"]}
        if c["who"] == "you" and not drafts_by.get(rid):
            kind = "problem" if c["stage"] == "problem" else "unassigned" if c["stage"] in ("new", "sourcing") else "proposal"
            need(f"case:{rid}", kind, "urgent" if (case["urgent"] or kind == "problem") else "high" if c["late"] else "normal", c["note"], f"{case['category'].replace('_', ' ').title()} for {who_name}.",
                 age_h=case["since_h"], **base)
        for l in leads:
            ref = (l.get("refund") or {})
            if ref.get("status") == "pending":
                need(f"refund:{l['id']}", "refund", "urgent", f"Approve a refund of ₹{int(ref.get('due_inr') or 0):,}", "A cancellation or no-show is waiting for your refund approval.",
                     lid=l["id"], age_h=_h(l.get("cancelled_at") or l.get("updated_at"), now), **base)
            elif l.get("needs_admin") and not drafts_by.get(rid):
                last = await db.case_events.find({"request_id": rid, "lead_id": l["id"], "actor": "system"}).sort("at", -1).to_list(1)
                need(f"flag:{l['id']}", "flagged", "high", last[0]["summary"] if last else "This job needs your attention", "Flagged by a timer. Open the case, then clear the flag.",
                     lid=l["id"], age_h=_h(last[0]["at"], now) if last else 0.0, **base)
            async for x in db.lead_extras.find({"lead_id": l["id"], "status": "pending_admin"}, {"_id": 0}):
                need(f"extra:{x['id']}", "extra", "high", f"Extra work: {x.get('title', '')} (₹{int(x.get('customer_price_inr') or 0):,})", "The vendor asked for extra work. Let the customer decide, or reject it.",
                     lid=l["id"], age_h=_h(x.get("created_at"), now), **base)

    # Tez's suggested actions (also for bookings with our own partners, which have no te request)
    for d in drafts:
        skill = d.get("skill", "")
        pr = "urgent" if skill == "no_show" else "high" if skill in ("no_vendor", "assign_partner") else "normal"
        need(f"draft:{d['id']}", "draft", pr, d["title"], d["why"], rid=d["rid"], draft_id=d["id"], skill=skill, scope=d.get("scope", "case"), ref=d.get("ref", d["rid"]),
             customer_message=d.get("customer_message"), age_h=_h(d.get("created_at"), now), customer="", category="", urgent=False)

    order = {"urgent": 0, "high": 1, "normal": 2}
    needs.sort(key=lambda n: (order[n["priority"]], -n.get("age_h", 0)))

    stage_order = ["new", "sourcing", "quotes", "booked", "progress", "confirm", "problem"]
    pipeline = []
    for s in stage_order:
        rows = [c for c in cases if c["stage"] == s]
        pipeline.append({"stage": s, "count": len(rows), "late": sum(1 for c in rows if c["late"]), "oldest_h": max((c["since_h"] for c in rows), default=0.0)})
    week_dt, week = now - timedelta(days=7), (now - timedelta(days=7)).isoformat()
    done_ids = {r["_id"] async for r in db.te_requests.find({"status": {"$in": ["completed", "resolved", "closed"]}, "updated_at": {"$gte": week_dt}}, {"_id": 1})}
    done_ids |= {l["request_id"] async for l in db.vendor_leads.find({"status": "confirmed", "confirmed_at": {"$gte": week}}, {"request_id": 1})}

    day = (now - timedelta(hours=24)).isoformat()
    ran = await db.agent_drafts.find({"status": "executed", "decided_at": {"$gte": (now - timedelta(days=2)).isoformat()}}, {"_id": 0}).sort("decided_at", -1).to_list(15)
    auto_24 = await db.agent_drafts.count_documents({"status": "executed", "decided_by": VA.AUTO_WHO, "decided_at": {"$gte": day}})
    by_you_24 = await db.agent_drafts.count_documents({"status": "executed", "decided_by": {"$ne": VA.AUTO_WHO}, "decided_at": {"$gte": day}})
    activity = [{"id": d["id"], "title": d["title"], "by": d.get("decided_by") or "", "auto": d.get("decided_by") == VA.AUTO_WHO, "at": d.get("decided_at"), "result": d.get("result", ""), "ref": d.get("ref", d["rid"])} for d in ran]

    return {
        "generated_at": now.isoformat(),
        "counts": {"needs_you": len(needs), "urgent": sum(1 for n in needs if n["priority"] == "urgent"), "active": len(cases), "late": sum(1 for c in cases if c["late"]),
                   "tez_on_it": sum(1 for c in cases if c["who"] == "tez"), "done_7d": len(done_ids)},
        "needs_you": needs,
        "cases": sorted(cases, key=lambda c: (not c["late"], -c["since_h"])),
        "pipeline": pipeline,
        "agent": {"mode": mode, "auto_allowed": sorted(VA.AUTO_ALLOWED), "autonomy": auto, "per_hour_cap": VA.AUTO_PER_HOUR, "auto_24h": auto_24, "by_you_24h": by_you_24,
                  "pending": len(drafts), "activity": activity},
        "readiness": await _readiness(mode, auto, now),
        "standards": [{"key": k, "label": lab, "help": hp, "unit": unit, "min": lo, "max": hi, "value": pol[k], "default": VO.DEFAULT_POLICY[k], "changed": pol[k] != VO.DEFAULT_POLICY[k]}
                      for k, lab, hp, unit, lo, hi in STANDARDS],
    }


async def _readiness(mode: str, auto: list, now) -> list[dict]:
    """What Tez needs from the admin to move faster. Each check says what is wrong and what to do about it."""
    checks = []

    def add(key, ok, title, detail, fix=""):
        checks.append({"key": key, "ok": ok, "title": title, "detail": detail, "fix": fix})

    add("agent_on", mode != "off", "Tez agent is on" if mode != "off" else "Tez agent is paused", "Tez checks every case a few minutes and suggests the next step." if mode != "off" else "Nothing is being checked or suggested while it is paused.",
        "" if mode != "off" else "Turn it on under How Tez works.")
    add("autonomy", len(auto) >= 3, f"Tez can act on its own for {len(auto)} of {len(VA.AUTO_ALLOWED)} steps",
        "Steps Tez can't do alone wait for your approval, so each one adds a delay." if len(auto) < len(VA.AUTO_ALLOWED) else "Asking vendors, recommending and nudging run without waiting for you.",
        "" if len(auto) >= 3 else "Allow more steps under How Tez works. Money steps always stay with you.")

    vendors = await db.users.find({"role": "partner", "status": "active", "partner.type": "vendor"}, {"_id": 0, "partner": 1, "name": 1}).to_list(500)
    verified = [v for v in vendors if V._is_verified(v)]
    waiting = [v for v in vendors if not V._is_verified(v)]
    cover: dict = {}
    for v in verified:
        for c in v["partner"].get("categories") or []:
            cover[c] = cover.get(c, 0) + 1
    month = now - timedelta(days=30)
    demand: dict = {}
    async for r in db.te_requests.find({"created_at": {"$gte": month}}, {"category": 1}):
        c = V._slug(r.get("category", ""))
        if c:
            demand[c] = demand.get(c, 0) + 1
    thin = sorted([(c, n) for c, n in demand.items() if cover.get(c, 0) < 2], key=lambda x: -x[1])
    add("coverage", not thin, "Every requested service has 2+ verified vendors" if not thin else f"{len(thin)} requested service(s) have fewer than 2 verified vendors",
        "Tez asks up to 3 vendors per request; with fewer it waits longer for a quote." if thin else "Quotes should arrive quickly.",
        ("Add vendors for: " + ", ".join(f"{c.replace('_', ' ')} ({cover.get(c, 0)} vendor, {n} requests)" for c, n in thin[:5])) if thin else "")
    add("verification", not waiting, "All vendors are verified" if not waiting else f"{len(waiting)} vendor(s) waiting for verification",
        "Tez only sends requests to verified vendors." if waiting else "", "Finish their checks in Partners." if waiting else "")
    nohours = [v for v in verified if not ((v["partner"].get("vendor") or {}).get("working_hours"))]
    add("hours", not nohours, "Verified vendors have set their working hours" if not nohours else f"{len(nohours)} verified vendor(s) haven't set working hours",
        "Without hours customers can pick any time and the vendor has to reject it, which slows scheduling." if nohours else "", ("Ask: " + ", ".join(((v["partner"].get("vendor") or {}).get("business_name") or v.get("name") or "?") for v in nohours[:4])) if nohours else "")
    return checks


class StandardsIn(BaseModel):
    values: dict


@center_router.get("/summary")
async def summary(admin: dict = Depends(admin_only)):
    return await build_summary()


@center_router.put("/standards")
async def set_standards(body: StandardsIn, admin: dict = Depends(admin_only)):
    cur = (await db.settings.find_one({"id": "global"}, {"vendor_policy": 1}) or {}).get("vendor_policy") or {}
    new = dict(cur)
    for k, v in body.values.items():
        spec = STANDARD_KEYS.get(k)
        if not spec:
            raise HTTPException(400, f"Unknown standard: {k}")
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{spec[1]} must be a whole number")
        if not spec[4] <= n <= spec[5]:
            raise HTTPException(400, f"{spec[1]} must be between {spec[4]} and {spec[5]} {spec[3]}")
        new[k] = n
    pol = {**VO.DEFAULT_POLICY, **new}
    if pol["rfq_remind_hours"] >= pol["rfq_escalate_hours"]:
        raise HTTPException(400, "The reminder must come before the flag to you")
    if pol["late_ping_mins"] >= pol["late_escalate_mins"] or pol["late_escalate_mins"] > pol["no_show_mins"]:
        raise HTTPException(400, "Order the lateness steps: ping, then flag to you, then no-show")
    await db.settings.update_one({"id": "global"}, {"$set": {"vendor_policy": new}}, upsert=True)
    await audit(admin, "vendor_standards_changed", "settings", "global", {k: new[k] for k in body.values})
    return {"ok": True}
