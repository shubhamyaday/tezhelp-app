"""Running a vendor job after it is booked: scheduling, reschedules, cancellations, delays, no-shows, refunds and the timers that watch them.

Principles
  * Both sides agree a time. A proposal never changes the booked time until the other side accepts.
  * A cancellation never moves money by itself: it records what is due under the policy and an admin approves the refund.
  * The timers only notify, flag cases for an admin and tidy up. They never charge, refund or pick a new provider.
  * Every timer fires at most once per job (claimed atomically), so running them often is safe.
"""
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    import backend.vendors as V
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    import vendors as V

ops_router = APIRouter(prefix="/api")

DEFAULT_POLICY = {"free_cancel_hours": 24, "late_cancel_fee_pct": 25, "arrival_window_mins": 120, "late_ping_mins": 15, "late_escalate_mins": 30,
                  "no_show_mins": 60, "rfq_remind_hours": 3, "rfq_escalate_hours": 6, "auto_confirm_hours": 24, "schedule_reply_hours": 6,
                  "schedule_escalate_hours": 24, "max_reschedules": 3, "feedback_nudge_hours": 2,
                  # our own partners
                  "ack_remind_mins": 30, "ack_escalate_mins": 90, "partner_late_ping_mins": 15, "partner_late_escalate_mins": 30, "partner_no_show_mins": 60,
                  "unassigned_window_hours": 72, "stall_extra_mins": 90}


async def policy() -> dict:
    s = await db.settings.find_one({"id": "global"}, {"vendor_policy": 1}) or {}
    return {**DEFAULT_POLICY, **(s.get("vendor_policy") or {})}


def slot_start(date_s: str, time_s: str) -> datetime:
    """A date and clock time in India, as UTC."""
    try:
        d = datetime.fromisoformat(f"{date_s}T{time_s}:00").replace(tzinfo=IST)
    except ValueError:
        raise HTTPException(400, "Pick a valid date and time")
    return d.astimezone(timezone.utc)


def sched_doc(date_s: str, time_s: str, window: int, by: str) -> dict:
    st = slot_start(date_s, time_s)
    return {"date": date_s, "time": time_s, "start_at": V._iso(st), "end_at": V._iso(st + timedelta(minutes=window)), "window_mins": window, "by": by, "at": now_iso()}


def _label(s: dict) -> str:
    st = datetime.fromisoformat(s["start_at"].replace("Z", "+00:00")).astimezone(IST)
    en = datetime.fromisoformat(s["end_at"].replace("Z", "+00:00")).astimezone(IST)
    return f"{st.strftime('%a %-d %b')}, {st.strftime('%H:%M')}–{en.strftime('%H:%M')}"


async def _notify_customer(rid: str, title: str, body: str) -> None:
    r = await db.te_requests.find_one({"_id": rid}) or {}
    await notify(r.get("customer_id", ""), "booking_update", title, body, "/te-requests")


async def _flag(lead: dict, kind: str, summary: str) -> None:
    await db.vendor_leads.update_one({"id": lead["id"]}, {"$set": {"needs_admin": True}})
    await V.log_event(lead["request_id"], "system", kind, summary, lead["id"])
    for a in await V._admins():
        await notify(a, "booking_update", "Vendor job needs attention", summary[:120], "/admin")


# ------------------------------------------------------------------ scheduling
class SlotIn(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    time: str = Field(pattern=r"^\d{2}:\d{2}$")


class RespondIn(BaseModel):
    accept: bool


async def propose(lead: dict, body: SlotIn, by: str) -> dict:
    if lead["status"] not in ("won", "redo_requested"):
        raise HTTPException(409, "The time can only be changed before the work starts")
    pol = await policy()
    s = sched_doc(body.date, body.time, pol["arrival_window_mins"], by)
    st = datetime.fromisoformat(s["start_at"].replace("Z", "+00:00"))
    if st < V._now() + timedelta(hours=1):
        raise HTTPException(400, "Pick a time at least an hour from now")
    if st > V._now() + timedelta(days=30):
        raise HTTPException(400, "Pick a time within the next 30 days")
    if lead.get("schedule") and int(lead.get("reschedules", 0)) >= pol["max_reschedules"]:
        raise HTTPException(409, "This job has been rescheduled the maximum number of times. Please contact TezHelp.")
    if by == "customer":                                   # the vendor's calendar decides which times can be asked for
        try:
            from backend import vendor_calendar as VC
        except ModuleNotFoundError:
            import vendor_calendar as VC
        VC.db = db
        if not await VC.slot_ok(lead["vendor_id"], body.date, body.time, exclude_lead=lead["id"]):
            raise HTTPException(409, "The provider isn't free at that time. Pick one of their open slots.")
    await db.vendor_leads.update_one({"id": lead["id"]}, {"$set": {"schedule_proposal": s}})
    first = not lead.get("schedule")
    await V.log_event(lead["request_id"], by, "schedule_proposed", f"{'Customer' if by == 'customer' else 'Vendor'} proposed {_label(s)}", lead["id"], customer_visible=True)
    if by == "customer":
        await notify(lead["vendor_id"], "booking_update", "Customer proposed a time" if first else "Customer wants to reschedule", _label(s), "/partner")
    else:
        await _notify_customer(lead["request_id"], "Your provider proposed a time" if first else "Your provider wants to reschedule", f"{_label(s)}. Open the request to accept or suggest another.")
    return s


async def respond(lead: dict, accept: bool, by: str) -> None:
    p = lead.get("schedule_proposal")
    if not p:
        raise HTTPException(409, "There's no proposed time to answer")
    if p["by"] == by:
        raise HTTPException(403, "The other side has to answer your proposal")
    if lead["status"] not in ("won", "redo_requested"):
        raise HTTPException(409, "The time can only be changed before the work starts")
    rid = lead["request_id"]
    who = "Customer" if by == "customer" else "Vendor"
    if not accept:
        await db.vendor_leads.update_one({"id": lead["id"]}, {"$unset": {"schedule_proposal": ""}})
        await V.log_event(rid, by, "schedule_declined", f"{who} declined {_label(p)}", lead["id"], customer_visible=True)
        if by == "customer":
            await notify(lead["vendor_id"], "booking_update", "Time declined", "The customer can't do that time. Propose another.", "/partner")
        else:
            await _notify_customer(rid, "Time declined", "Your provider can't do that time. Please suggest another.")
        return
    changed = bool(lead.get("schedule"))
    otp_expiry = V._iso(datetime.fromisoformat(p["end_at"].replace("Z", "+00:00")) + timedelta(hours=2))
    await db.vendor_leads.update_one({"id": lead["id"], "status": {"$in": ["won", "redo_requested"]}}, {"$set": {"schedule": p, "otp.expires_at": otp_expiry, "alerts": {}}, "$unset": {"schedule_proposal": ""},
                                                                         **({"$inc": {"reschedules": 1}} if changed else {})})
    await db.te_requests.update_one({"_id": rid}, {"$set": {"scheduled_for": _label(p)}})
    await V.log_event(rid, by, "rescheduled" if changed else "scheduled", f"{'Rescheduled to' if changed else 'Scheduled for'} {_label(p)} (agreed by {who.lower()})", lead["id"], customer_visible=True)
    if by == "customer":
        await notify(lead["vendor_id"], "booking_update", "Time confirmed", _label(p), "/partner")
    else:
        await _notify_customer(rid, "Time confirmed", f"{_label(p)}. You'll get a reminder before the visit.")


@ops_router.post("/te/jobs/{lid}/schedule")
async def customer_propose(lid: str, body: SlotIn, user: dict = Depends(current_user)):
    lead = await V._my_job(lid, user)
    await propose(lead, body, "customer")
    return await V.job_view_for_customer(await db.vendor_leads.find_one({"id": lid}), True)


@ops_router.post("/te/jobs/{lid}/schedule/respond")
async def customer_respond(lid: str, body: RespondIn, user: dict = Depends(current_user)):
    lead = await V._my_job(lid, user)
    await respond(lead, body.accept, "customer")
    return await V.job_view_for_customer(await db.vendor_leads.find_one({"id": lid}), True)


@ops_router.post("/vendor/leads/{lid}/schedule")
async def vendor_propose(lid: str, body: SlotIn, user: dict = Depends(V.vendor_only)):
    lead = await V._my_lead(lid, user)
    await propose(lead, body, "vendor")
    return await V.lead_view(await db.vendor_leads.find_one({"id": lid}))


@ops_router.post("/vendor/leads/{lid}/schedule/respond")
async def vendor_respond(lid: str, body: RespondIn, user: dict = Depends(V.vendor_only)):
    lead = await V._my_lead(lid, user)
    await respond(lead, body.accept, "vendor")
    return await V.lead_view(await db.vendor_leads.find_one({"id": lid}))


# ------------------------------------------------------------------ cancellation, no-show, refunds
async def cancel_terms(lead: dict) -> dict:
    """What a customer cancellation costs under the policy: free well before the visit, a percentage of the price if it is close."""
    pol = await policy()
    paid = float((lead.get("payment") or {}).get("amount") or 0)
    s = lead.get("schedule")
    hours = None
    fee = 0.0
    if s:
        hours = (datetime.fromisoformat(s["start_at"].replace("Z", "+00:00")) - V._now()).total_seconds() / 3600
        if hours < pol["free_cancel_hours"]:
            fee = round(paid * pol["late_cancel_fee_pct"] / 100, 2)
    return {"paid_inr": paid, "fee_inr": fee, "refund_inr": round(paid - fee, 2), "free": fee == 0, "free_until_hours_before": pol["free_cancel_hours"], "hours_to_start": None if hours is None else round(hours, 1)}


async def reopen_quotes(rid: str, failed_lead_id: str) -> int:
    """After the booked vendor drops out, the customer's other quotes become available again."""
    n = 0
    async for o in db.vendor_leads.find({"request_id": rid, "id": {"$ne": failed_lead_id}, "status": "lost", "request_cancelled": {"$ne": True}, "quote": {"$ne": None}}):
        await db.vendor_leads.update_one({"id": o["id"]}, {"$set": {"status": "quoted", "reopened": True}})
        n += 1
    await db.te_requests.update_one({"_id": rid}, {"$set": {"approval": None, "provider": None, "scheduled_for": None}})
    await V._te_sync(rid, "sourcing", "Your provider cancelled, so we're finding you another")
    return n


class ReasonIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300)


@ops_router.get("/te/jobs/{lid}/cancel-terms")
async def customer_cancel_terms(lid: str, user: dict = Depends(current_user)):
    lead = await V._my_job(lid, user)
    if lead["status"] != "won":
        raise HTTPException(409, "This job can't be cancelled here. Please contact TezHelp.")
    return await cancel_terms(lead)


@ops_router.post("/te/jobs/{lid}/cancel")
async def customer_cancel(lid: str, body: ReasonIn, user: dict = Depends(current_user)):
    lead = await V._my_job(lid, user)
    if lead["status"] != "won":
        raise HTTPException(409, "This job can't be cancelled here. Please contact TezHelp.")
    t = await cancel_terms(lead)
    res = await db.vendor_leads.update_one({"id": lid, "status": "won"}, {"$set": {"status": "cancelled", "cancel": {"by": "customer", "reason": body.reason.strip(), "at": now_iso()},
                                                                                    "refund": {"status": "pending" if t["refund_inr"] > 0 else "none", "due_inr": t["refund_inr"], "fee_inr": t["fee_inr"]}, "needs_admin": t["refund_inr"] > 0}})
    if not res.modified_count:
        raise HTTPException(409, "Already cancelled")
    rid = lead["request_id"]
    await V._te_sync(rid, "cancelled", "You cancelled the booking")
    fee_txt = "free" if t["free"] else "fee ₹{:,.0f}".format(t["fee_inr"])
    await V.log_event(rid, "customer", "cancelled", f"Customer cancelled ({fee_txt}), refund due ₹{t['refund_inr']:,.0f}: {body.reason.strip()[:100]}", lid, t, True)
    await notify(lead["vendor_id"], "booking_update", "Job cancelled by the customer", body.reason.strip()[:100], "/partner")
    for a in await V._admins():
        await notify(a, "payment", "Refund to approve", f"{rid}: ₹{t['refund_inr']:,.0f} due to the customer.", "/admin")
    return {"ok": True, **t}


@ops_router.post("/vendor/leads/{lid}/cancel")
async def vendor_cancel(lid: str, body: ReasonIn, user: dict = Depends(V.vendor_only)):
    lead = await V._my_lead(lid, user)
    if lead["status"] != "won":
        raise HTTPException(409, "You can only cancel before the work has started")
    await _drop_vendor(lead, "vendor_cancelled", "vendor", body.reason.strip())
    return await V.lead_view(await db.vendor_leads.find_one({"id": lid}))


async def _drop_vendor(lead: dict, status: str, actor: str, reason: str) -> None:
    paid = float((lead.get("payment") or {}).get("amount") or 0)
    await db.vendor_leads.update_one({"id": lead["id"], "status": "won"}, {"$set": {"status": status, "cancel": {"by": actor, "reason": reason, "at": now_iso()}, "needs_admin": True,
                                                                                    "refund": {"status": "pending" if paid else "none", "due_inr": paid, "fee_inr": 0}}})
    rid = lead["request_id"]
    n = await reopen_quotes(rid, lead["id"])
    word = "cancelled the job" if status == "vendor_cancelled" else "didn't turn up"
    await V.log_event(rid, actor, status, f"Vendor {word}: {reason[:100]}. Full refund of ₹{paid:,.0f} due. {n} other quote(s) reopened.", lead["id"], customer_visible=True)
    await _notify_customer(rid, "Your provider can't do the job", f"We're sorry. A full refund is being processed and {n} other quote(s) are available to choose from." if n else "We're sorry. A full refund is being processed and we'll find you another provider.")
    for a in await V._admins():
        await notify(a, "payment", "Vendor dropped a booked job", f"{rid}: full refund of ₹{paid:,.0f} to approve.", "/admin")


@ops_router.post("/admin/vendor-leads/{lid}/no-show")
async def mark_no_show(lid: str, body: ReasonIn, admin: dict = Depends(admin_only)):
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead or lead["status"] != "won":
        raise HTTPException(409, "Only a booked job that hasn't started can be marked a no-show")
    await _drop_vendor(lead, "no_show", "admin", body.reason.strip())
    await audit(admin, "vendor_no_show", "vendor_lead", lid, {"reason": body.reason})
    return {"ok": True}


class RefundIn(BaseModel):
    amount_inr: Optional[float] = Field(default=None, gt=0)


async def _razorpay_refund(payment_id: str, paise: int, receipt: str) -> dict:
    from starlette.concurrency import run_in_threadpool
    rz = razorpay_client()
    return await run_in_threadpool(rz.payment.refund, payment_id, {"amount": paise, "receipt": receipt})


refund_fn: Callable = _razorpay_refund   # replaced in tests


@ops_router.post("/admin/vendor-leads/{lid}/refund")
async def approve_refund(lid: str, body: RefundIn, admin: dict = Depends(admin_only)):
    """Admin-only. Refunds the amount due under the policy by default, or a different amount up to what the customer paid."""
    lead = await db.vendor_leads.find_one({"id": lid})
    rf = (lead or {}).get("refund") or {}
    if not lead or rf.get("status") not in ("pending",):
        raise HTTPException(409, "There's no refund waiting on this job")
    order = await db.orders.find_one({"id": (lead.get("payment") or {}).get("order_id")})
    if not order or order.get("status") != "PAID" or not order.get("razorpay_payment_id"):
        raise HTTPException(400, "Payment is not captured")
    amount = float(body.amount_inr if body.amount_inr is not None else rf["due_inr"])
    if amount > float(order["amount"]):
        raise HTTPException(400, "That's more than the customer paid")
    claimed = await db.vendor_leads.update_one({"id": lid, "refund.status": "pending"}, {"$set": {"refund.status": "processing"}})
    if not claimed.modified_count:
        raise HTTPException(409, "This refund is already being processed")
    try:
        r = await refund_fn(order["razorpay_payment_id"], int(round(amount * 100)), "vr_" + lid[:30])
    except Exception as e:  # noqa: BLE001
        await db.vendor_leads.update_one({"id": lid}, {"$set": {"refund.status": "pending"}})
        raise HTTPException(502, f"Refund failed: {e}")
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"refund.status": "refunded", "refund.amount_inr": amount, "refund.id": r.get("id"), "refund.at": now_iso(), "needs_admin": False}})
    await db.orders.update_one({"id": order["id"]}, {"$set": {"refund_id": r.get("id"), "refunded_at": now_iso()}})
    try:
        try:
            from backend.vendor_money import clawback
        except ModuleNotFoundError:
            from vendor_money import clawback
        await clawback(lead, amount)                              # if the vendor was already paid for this job, recover their share next time
    except Exception as e:  # noqa: BLE001
        import logging
        logging.getLogger("vendor_ops").error(f"clawback failed for {lid}: {e}")
    rid = lead["request_id"]
    await V.log_event(rid, "admin", "refund", f"Refund of ₹{amount:,.0f} approved by {admin.get('name') or 'admin'}", lid, {"refund_id": r.get("id")}, True)
    await _notify_customer(rid, "Refund processed", f"₹{amount:,.0f} is being refunded to your original payment method.")
    await audit(admin, "vendor_refund", "vendor_lead", lid, {"amount": amount})
    return {"ok": True, "amount_inr": amount}


class ResolveIn(BaseModel):
    note: str = Field(default="", max_length=300)


@ops_router.post("/admin/vendor-leads/{lid}/resolve")
async def resolve_flag(lid: str, body: ResolveIn, admin: dict = Depends(admin_only)):
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Lead not found")
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"needs_admin": False}})
    await V.log_event(lead["request_id"], "admin", "resolved", "Admin cleared the flag" + (f": {body.note.strip()}" if body.note.strip() else ""), lid)
    return {"ok": True}


# ------------------------------------------------------------------ timers
async def _claim(lead_id: str, key: str) -> bool:
    res = await db.vendor_leads.update_one({"id": lead_id, f"alerts.{key}": {"$exists": False}}, {"$set": {f"alerts.{key}": now_iso()}})
    return bool(res.modified_count)


def _t(s: Optional[str]) -> Optional[datetime]:
    return V._parse(s)


async def job_tick(now: Optional[datetime] = None) -> dict:
    """Watches every open lead and booked job. Safe to run as often as you like: each step fires once per job."""
    now = now or V._now()
    pol = await policy()
    done: dict = {}

    def hit(k):
        done[k] = done.get(k, 0) + 1

    async for l in db.vendor_leads.find({"status": {"$in": ["open", "quoted", "won", "work_done"]}}):
        rid, lid, st = l["request_id"], l["id"], l["status"]
        age = lambda ts: (now - (_t(ts) or now)).total_seconds() / 3600  # noqa: E731
        if st == "open":                                            # a vendor hasn't answered the quote request
            if age(l.get("created_at")) >= pol["rfq_escalate_hours"] and await _claim(lid, "rfq_escalate"):
                await _flag(l, "vendor_silent", f"A vendor hasn't answered a quote request after {pol['rfq_escalate_hours']} hours"); hit("rfq_escalate")
            elif age(l.get("created_at")) >= pol["rfq_remind_hours"] and await _claim(lid, "rfq_remind"):
                await notify(l["vendor_id"], "booking_update", "Quote request waiting", "A customer is waiting for your quote.", "/partner")
                await V.log_event(rid, "system", "rfq_reminder", "Reminded vendor to quote", lid); hit("rfq_remind")
        elif st == "work_done":
            done_at = _t(l.get("done_at"))
            if done_at and not l.get("feedback") and (now - done_at).total_seconds() / 3600 >= pol["feedback_nudge_hours"] and await _claim(lid, "feedback_nudge"):
                await _notify_customer(rid, "How was the work?", "Confirm it and leave feedback. You have 24 hours to ask for a re-do."); hit("feedback_nudge")
            if done_at and (now - done_at).total_seconds() / 3600 >= pol["auto_confirm_hours"] and await _claim(lid, "auto_confirm"):
                await db.vendor_leads.update_one({"id": lid, "status": "work_done"}, {"$set": {"status": "confirmed", "confirmed_at": now_iso(), "auto_confirmed": True}})
                await V._te_sync(rid, "completed", "Confirmed automatically")
                await V.log_event(rid, "system", "auto_confirmed", f"No response for {pol['auto_confirm_hours']} hours, so the work was confirmed automatically", lid, customer_visible=True); hit("auto_confirm")
        elif st == "won":
            s = l.get("schedule")
            prop = l.get("schedule_proposal")
            if prop:                                                  # waiting on the other side to answer a time
                a = age(prop["at"])
                if a >= pol["schedule_escalate_hours"] and await _claim(lid, "sched_escalate"):
                    await _flag(l, "schedule_stuck", "A proposed time hasn't been answered"); hit("sched_escalate")
                elif a >= pol["schedule_reply_hours"] and await _claim(lid, "sched_remind"):
                    target = l["vendor_id"] if prop["by"] == "customer" else None
                    if target:
                        await notify(target, "booking_update", "Please answer the proposed time", "The customer is waiting.", "/partner")
                    else:
                        await _notify_customer(rid, "Please answer the proposed time", "Your provider is waiting for you to accept or suggest another.")
                    hit("sched_remind")
            if not s:                                                 # booked but still no time
                a = age((l.get("payment") or {}).get("paid_at") or l.get("awarded_at"))
                if a >= 12 and await _claim(lid, "sched_missing_admin"):
                    await _flag(l, "no_time_agreed", "Booked 12 hours ago and still no time agreed"); hit("sched_missing_admin")
                elif a >= 2 and await _claim(lid, "sched_missing"):
                    await notify(l["vendor_id"], "booking_update", "Agree a time", "Propose a time with the customer.", "/partner")
                    await _notify_customer(rid, "Pick a time for your visit", "Choose a time that suits you, or accept the one your provider proposes."); hit("sched_missing")
                continue
            start, end = _t(s["start_at"]), _t(s["end_at"])
            if not start or not end:
                continue
            until = (start - now).total_seconds() / 3600
            if 0 < until <= 24 and await _claim(lid, "remind_24h"):
                await _notify_customer(rid, "Visit tomorrow", f"{_label(s)}. Keep your start code ready."); await notify(l["vendor_id"], "booking_update", "Job tomorrow", _label(s), "/partner"); hit("remind_24h")
            if 0 < until <= 2 and await _claim(lid, "remind_2h"):
                await _notify_customer(rid, "Visit soon", f"Your provider arrives between {_label(s)}."); await notify(l["vendor_id"], "booking_update", "Job in 2 hours", _label(s), "/partner"); hit("remind_2h")
            late = (now - end).total_seconds() / 60
            if late >= pol["no_show_mins"] and await _claim(lid, "no_show_flag"):
                await _flag(l, "no_show_flag", f"Vendor hasn't started {pol['no_show_mins']} minutes after the arrival window"); hit("no_show_flag")
                await _notify_customer(rid, "We're sorry you're waiting", "We're looking into this now and will contact you shortly.")
            elif late >= pol["late_escalate_mins"] and await _claim(lid, "late_escalate"):
                await _flag(l, "delay_escalated", f"Vendor is {pol['late_escalate_mins']}+ minutes past the arrival window"); hit("late_escalate")
                await _notify_customer(rid, "Your provider is running late", "We've asked them for an update. You can also reschedule or cancel from your request.")
            elif late >= pol["late_ping_mins"] and await _claim(lid, "late_ping"):
                await notify(l["vendor_id"], "booking_update", "Are you on the way?", "The arrival window has passed. Please update the customer.", "/partner")
                await V.log_event(rid, "system", "delay", "Arrival window passed; vendor pinged", lid, customer_visible=True); hit("late_ping")
    return done


async def vendor_job_loop():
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
            await job_tick()
        except Exception as e:  # noqa: BLE001
            logging.getLogger("vendor_ops").error(f"job tick failed: {e}")
        await asyncio.sleep(300)
