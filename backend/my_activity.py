"""Customer: one feed for everything they have booked, and everything waiting on them.

Two kinds of booking sit side by side:
  - "tezhelp"     a TezHelp service booking (our own partners)
  - "marketplace" a job a vendor won through a Tez request (an independent provider)
Each carries the same live stage so the app can show "allocated / on the way / reached / in progress / completed" the same way for both.
`approvals` is everything that needs the customer to act, so nothing waits silently. `soon` is what starts in the next 24 hours.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

try:
    from backend import features as FX
except ModuleNotFoundError:
    import features as FX

activity_router = APIRouter(prefix="/api/my")

STAGES = ["Booked", "Allocated", "On the way", "Reached", "In progress", "Completed"]
REQUEST_DONE = ("cancelled", "unable_to_fulfill", "closed", "resolved", "completed")
WON_FAMILY = ("won", "started", "work_done", "confirmed", "redo_requested")
SOON_H = 24


async def _none():
    return
    yield  # an empty async iterator


def _dt(v) -> Optional[datetime]:
    if not v:
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


ACRONYMS = {"ac", "tv", "ro", "ups", "cctv", "led", "wifi", "ev", "gst", "id"}


def _pretty(c: str) -> str:
    words = c.replace("_", " ").split()
    return " ".join(w.upper() if w.lower() in ACRONYMS else (w.capitalize() if i == 0 else w.lower()) for i, w in enumerate(words))


def _stage(step: int, label: str, tone: str, note: str = "") -> dict:
    return {"step": step, "of": len(STAGES) - 1, "label": label, "tone": tone, "note": note, "steps": STAGES}


def tezhelp_stage(b: dict) -> dict:
    st, prog = b.get("status"), b.get("progress") or ""
    if st == "pending_payment":
        return _stage(0, "Payment pending", "warning", "Pay to confirm this booking.")
    if st == "cancelled":
        return _stage(0, "Cancelled", "error")
    if st == "completed":
        return _stage(5, "Completed", "success")
    if st == "no_show":
        return _stage(0, "Missed", "error")
    if prog == "completed":
        return _stage(5, "Completed", "success")
    if st == "in_progress" or prog == "started":
        return _stage(4, "In progress", "info", "Your service is under way.")
    if prog == "arrived":
        return _stage(3, "Reached", "info", "Your partner is at your door. Share your start code.")
    if prog == "on_the_way":
        return _stage(2, "On the way", "info", "Your partner is heading to you.")
    if b.get("assigned_to"):
        return _stage(1, "Partner allocated", "success", f"{b.get('assigned_name') or 'Your partner'} will do this visit.")
    return _stage(0, "Confirmed, finding your partner", "muted", "We are allocating a partner. You will be told as soon as it is done.")


def market_stage(l: dict) -> dict:
    st, prog = l.get("status"), l.get("progress") or ""
    if st in ("cancelled", "vendor_cancelled", "no_show"):
        return _stage(0, "Cancelled", "error")
    if st == "confirmed":
        return _stage(5, "Completed", "success")
    if st == "work_done":
        return _stage(5, "Work done, please confirm", "warning", "Check the work and confirm it to close the job.")
    if st == "redo_requested":
        return _stage(1, "Redo requested", "warning")
    if st == "started" or prog == "started":
        return _stage(4, "In progress", "info", "The provider is working on it.")
    if prog == "arrived":
        return _stage(3, "Reached", "info", "The provider is at your door. Share your start code.")
    if prog == "on_the_way":
        return _stage(2, "On the way", "info", "The provider is heading to you.")
    if not l.get("schedule"):
        return _stage(0, "Choose a time", "warning", "Pick a time that suits you so the provider can plan.")
    if l.get("crew_id") or l.get("crew_name"):
        return _stage(1, "Provider allocated", "success", f"{l.get('crew_name') or 'A provider'} is assigned.")
    return _stage(0, "Booked, scheduled", "muted", "Your provider will assign the person who comes.")


def _is_open(stage: dict) -> bool:
    return stage["label"] not in ("Completed", "Cancelled", "Missed")


async def build(user: dict) -> dict:
    await expire_stale_pending()
    uid, now_ = user["id"], now()
    fx = await FX.get(fresh=True)
    out: list[dict] = []
    approvals: list[dict] = []

    # ---- TezHelp bookings
    async for b in db.bookings.find({"user_id": uid, "status": {"$ne": "expired"}}, {"_id": 0, "idempotency_key": 0, "site_otp": 0}).sort([("date", -1), ("slot", -1)]).limit(200):
        sg = tezhelp_stage(b)
        try:
            start = slot_datetime(b["date"], b["slot"])
        except Exception:  # noqa: BLE001
            start = None
        out.append({"id": b["id"], "source": "tezhelp", "title": b["service_name"], "code": b.get("code"), "date": b["date"], "slot": b["slot"],
                    "start_at": start.isoformat() if start else None, "status": b["status"], "stage": sg, "partner_name": b.get("assigned_name") or "",
                    "member": bool(b.get("is_member") or b.get("membership_id")), "href": f"/bookings/{b['id']}"})
        if b["status"] == "pending_payment":
            approvals.append({"kind": "payment", "title": f"Pay for {b['service_name']}", "text": "Your slot is held. Pay to confirm it.", "cta": "Pay now", "href": f"/bookings/{b['id']}", "ref": b["id"]})
    ids = [x["id"] for x in out]
    if ids:
        async for x in db.booking_extras.find({"booking_id": {"$in": ids}, "status": "pending_customer"}, {"_id": 0}):
            title = next((o["title"] for o in out if o["id"] == x["booking_id"]), "your booking")
            names = ", ".join(l.get("name", "") for l in x.get("lines") or [] if l.get("name"))[:80]
            who = (x.get("partner_name") or "Your partner").split(" ")[0]
            total = float(x.get("total") or 0)
            price = ("₹%.2f" % total).removesuffix(".00")
            text = f"{who} suggests {names}. {price} incl. GST. Nothing is charged unless you approve." if names else f"{who} suggests extra work. {price} incl. GST."
            approvals.append({"kind": "extra", "title": f"Approve extra work on {title}", "text": text, "cta": "Review", "href": f"/bookings/{x['booking_id']}", "ref": x["id"], "amount": total})

    # ---- marketplace jobs and quotes, grouped by the Tez request they belong to
    reqs = {} if not fx["vendor_marketplace"] else {r["_id"]: r async for r in db.te_requests.find({"customer_id": uid}, {"description": 1, "category": 1, "subcategory": 1, "status": 1}).sort("created_at", -1).limit(100)}
    dead = [rid for rid, r in reqs.items() if r.get("status") in REQUEST_DONE]
    if dead:                                                # heal older data: a cancelled request must not keep providers or quotes open
        await db.vendor_leads.update_many({"request_id": {"$in": dead}, "status": {"$in": ["open", "quoted"]}}, {"$set": {"status": "lost", "request_cancelled": True}})
    leads: dict[str, list[dict]] = {}
    if reqs:
        async for l in db.vendor_leads.find({"request_id": {"$in": list(reqs)}}, {"_id": 0, "otp": 0}):
            leads.setdefault(l["request_id"], []).append(l)
    for rid, ls in leads.items():
        r = reqs[rid]
        name = _pretty(r.get("subcategory") or r.get("category") or "Service")
        job = next((l for l in ls if l["status"] in WON_FAMILY), None)
        if job:
            sg = market_stage(job)
            sched = job.get("schedule") or {}
            st = _dt(sched.get("start_at"))
            vend = await db.users.find_one({"id": job["vendor_id"]}, {"name": 1, "partner.vendor.business_name": 1}) or {}
            vname = ((vend.get("partner") or {}).get("vendor") or {}).get("business_name") or vend.get("name") or ""
            out.append({"id": job["id"], "source": "marketplace", "title": name, "code": job.get("booking_code"),
                        "date": st.astimezone(IST).date().isoformat() if st else "", "slot": st.astimezone(IST).strftime("%H:%M") if st else "",
                        "start_at": st.isoformat() if st else None, "status": job["status"], "stage": sg, "partner_name": job.get("crew_name") or vname,
                        "vendor_name": vname, "member": False, "href": f"/te-requests?id={rid}", "request_id": rid})
            if not job.get("schedule") and job["status"] in ("won", "redo_requested"):
                approvals.append({"kind": "schedule", "title": f"Choose a time for {name}", "text": f"{vname or 'Your provider'} is booked. Pick when they should come.", "cta": "Pick a time", "href": f"/te-requests?id={rid}", "ref": job["id"]})
            elif job.get("schedule_proposal"):
                approvals.append({"kind": "schedule", "title": f"New time proposed for {name}", "text": "Your provider suggested a different time. Accept or choose another.", "cta": "Review", "href": f"/te-requests?id={rid}", "ref": job["id"]})
            if job["status"] == "work_done":
                approvals.append({"kind": "confirm", "title": f"Confirm {name} is done", "text": "Check the work. Confirm to close it, or ask for a redo.", "cta": "Confirm", "href": f"/te-requests?id={rid}", "ref": job["id"]})
        elif r.get("status") not in REQUEST_DONE:
            live = [l for l in ls if l["status"] == "quoted" and l.get("quote") and not (_dt((l["quote"] or {}).get("valid_until")) and _dt(l["quote"]["valid_until"]) < now_)]
            if live:
                approvals.append({"kind": "quote", "title": f"{len(live)} quote{'s' if len(live) > 1 else ''} ready for {name}", "text": "Compare the prices and book the one you like.", "cta": "Compare", "href": f"/te-requests?id={rid}", "ref": rid})

    # ---- Tez proposals waiting for a decision
    async for p in (db.te_proposals.find({"customer_id": uid, "status": {"$in": ["pending", "awaiting_payment"]}}).sort("created_at", -1).limit(5) if fx["tez_ai"] else _none()):
        exp = _dt(p.get("expires_at"))
        if p["status"] == "pending" and exp and exp < now_:
            continue
        approvals.append({"kind": "proposal", "title": "Tez is waiting for your OK", "text": str(p.get("summary") or "Review what Tez proposed."), "cta": "Review", "href": "/tez", "ref": p["id"]})

    def start_of(x):
        return _dt(x.get("start_at"))
    horizon = now_ + timedelta(hours=SOON_H)
    soon = [x for x in out if _is_open(x["stage"]) and x["stage"]["label"] != "Payment pending" and
            ((start_of(x) and start_of(x) <= horizon and start_of(x) >= now_ - timedelta(hours=12)) or x["stage"]["step"] in (2, 3, 4))]
    soon.sort(key=lambda x: start_of(x) or now_)
    active = [x for x in out if _is_open(x["stage"])]
    active.sort(key=lambda x: (start_of(x) or now_ + timedelta(days=365)))
    past = [x for x in out if not _is_open(x["stage"])]
    past.sort(key=lambda x: x.get("start_at") or x.get("date") or "", reverse=True)
    order = {"payment": 0, "proposal": 1, "extra": 2, "confirm": 3, "schedule": 4, "quote": 5}
    approvals.sort(key=lambda a: order.get(a["kind"], 9))
    return {"upcoming": active, "past": past, "soon": soon, "approvals": approvals, "counts": {"tezhelp": sum(1 for x in out if x["source"] == "tezhelp"), "marketplace": sum(1 for x in out if x["source"] == "marketplace")}}


@activity_router.get("/activity")
async def my_activity(user: dict = Depends(current_user)):
    return await build(user)
