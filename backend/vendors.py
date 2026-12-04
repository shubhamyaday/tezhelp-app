"""Vendors: vetted service businesses that quote for requests TezHelp's own team and membership don't cover.

Flow: a Tez request needs something outside the membership -> admin sends it to verified vendors of that category ("leads") ->
each vendor quotes or declines in the partner app -> admin awards one, which sets the provider on the request and suggests a
customer price (quote + TezHelp margin) -> the normal proposal / customer approval flow takes over.
Vendors never see a customer's phone number or exact address until they have been awarded the job.
"""
import hashlib
import hmac
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend import contact as _C
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only, VENDOR_CHECKS
except ModuleNotFoundError:
    import contact as _C
    from core import *  # noqa
    from partners import admin_only, partner_only, VENDOR_CHECKS

vendors_router = APIRouter(prefix="/api")

WON_FAMILY = ("won", "started", "work_done", "confirmed", "redo_requested")
REQUEST_DONE = ("cancelled", "unable_to_fulfill", "closed", "resolved", "completed")
REDO_HOURS = 24
OTP_HOURS = 72
OTP_MAX_TRIES = 5
FEEDBACK_TAGS = {"punctual", "clean_work", "fair_price", "polite", "explained_well", "needed_follow_up", "late", "overpriced"}

OPEN_REQUEST = {"submitted", "under_review", "clarification_required", "sourcing", "quote_pending", "proposal_ready", "awaiting_customer_approval"}


async def vendor_only(user: dict = Depends(partner_only)) -> dict:
    if (user.get("partner") or {}).get("type") != "vendor":
        raise HTTPException(403, "Vendors only")
    return user


def _is_verified(u: dict) -> bool:
    return ((u.get("partner") or {}).get("vendor") or {}).get("verification", {}).get("status") == "verified"


def _slug(c: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (c or "").strip().lower()).strip("_")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.isoformat().replace("+00:00", "Z")


def _parse(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat((s or "").replace("Z", "+00:00"))
    except ValueError:
        return None


async def log_event(request_id: str, actor: str, kind: str, summary: str, lead_id: str = "", data: dict | None = None, customer_visible: bool = False) -> None:
    """Append-only trail of everything that happens on an out-of-scope service. Never updated or deleted."""
    await db.case_events.insert_one({"id": uid(), "request_id": request_id, "lead_id": lead_id, "at": now_iso(), "actor": actor, "kind": kind,
                                     "summary": summary, "data": data or {}, "customer_visible": customer_visible})


def otp_code(lead_id: str, counter: int) -> str:
    """Six digits derived from a server secret, so the code is never stored. Changing the counter changes the code."""
    mac = hmac.new(JWT_SECRET.encode(), f"vendor-otp:{lead_id}:{counter}".encode(), hashlib.sha256).hexdigest()
    return f"{int(mac[:10], 16) % 1000000:06d}"


def new_otp_state(prev: dict | None = None) -> dict:
    return {"counter": int((prev or {}).get("counter", 0)) + 1, "attempts": 0, "used": False, "expires_at": _iso(_now() + timedelta(hours=OTP_HOURS))}


def customer_price(quote_inr: float, margin_pct: float) -> int:
    return int((Decimal(str(quote_inr)) * (Decimal(100) + Decimal(str(margin_pct))) / Decimal(100)).quantize(Decimal("1")))


async def vendor_margin(vendor_id: str) -> float:
    u = await db.users.find_one({"id": vendor_id}, {"partner": 1}) or {}
    return float((((u.get("partner") or {}).get("vendor")) or {}).get("commission_pct", 15))


async def vendor_stats(vendor_id: str) -> dict:
    """Facts customers see next to a quote. Computed from real jobs and reviews only."""
    leads = await db.vendor_leads.find({"vendor_id": vendor_id}, {"_id": 0}).to_list(2000)
    ratings = [l["feedback"]["rating"] for l in leads if l.get("feedback")]
    done = [l for l in leads if l.get("done_at")]
    failed = [l for l in leads if l["status"] in ("vendor_cancelled", "no_show")]
    redo = [l for l in leads if l.get("redo_count")]
    n = len(done) + len(failed)
    return {"rating": round(sum(ratings) / len(ratings), 1) if ratings else None, "reviews": len(ratings),
            "completion_rate": round(100 * len(done) / n) if n else None, "jobs_done": len(done),
            "redo_rate": round(100 * len(redo) / len(done)) if done else None}


async def _admins() -> list:
    return [a["id"] async for a in db.users.find({"role": "admin", "status": "active"}, {"id": 1}).limit(20)]


async def _request(rid: str) -> dict:
    r = await db.te_requests.find_one({"_id": rid})
    if not r:
        raise HTTPException(404, "Request not found")
    return r


def _area(home: dict) -> str:
    return ", ".join(x for x in (home.get("locality"), home.get("city")) if x)


async def lead_view(lead: dict) -> dict:
    """What the vendor may see. Contact details and the exact address appear only once the job is theirs."""
    r = await db.te_requests.find_one({"_id": lead["request_id"]}) or {}
    home = await db.households.find_one({"id": r.get("home_id")}, {"_id": 0}) or {}
    won = lead["status"] in WON_FAMILY
    out = {"id": lead["id"], "status": lead["status"], "category": r.get("category", ""), "subcategory": r.get("subcategory"),
           "description": r.get("description", ""), "urgency": r.get("urgency", "normal"), "preferred_time": r.get("preferred_time"),
           "area": _area(home), "created_at": lead.get("created_at"), "quote": lead.get("quote"), "updates": lead.get("updates", []),
           "request_closed": (r.get("status") not in OPEN_REQUEST) and not won}
    if won:
        cust = await db.users.find_one({"id": r.get("customer_id")}, {"_id": 0, "name": 1, "mobile": 1}) or {}
        otp = lead.get("otp") or {}
        done = lead["status"] in ("work_done", "confirmed")
        block = _C.customer_block(cust.get("name"), cust.get("mobile"), home, done)
        out["job"] = {"customer_name": block["customer_name"], "customer_mobile": block["customer_mobile"], "address": block["address"], "map_url": block["map_url"], "contact_hidden": done,
                      "access_instructions": block["access_instructions"], "scheduled_for": r.get("scheduled_for"),
                      "price_inr": (lead.get("payment") or {}).get("quote_inr"), "paid": bool(lead.get("payment")),
                      "needs_otp": lead["status"] == "won" and not otp.get("used"), "otp_locked": otp.get("attempts", 0) >= OTP_MAX_TRIES and not otp.get("used"),
                      "started_at": lead.get("started_at"), "done_at": lead.get("done_at"), "redo_reason": lead.get("redo_reason") if lead["status"] == "redo_requested" else None,
                      "schedule": lead.get("schedule"), "proposal": lead.get("schedule_proposal"), "can_cancel": lead["status"] == "won",
                      "crew_id": lead.get("crew_id"), "crew_name": lead.get("crew_name"), "crew_ack": (lead.get("crew_ack") or {}).get("status"), "progress": lead.get("progress"),
                      "photos": lead.get("photos") or []}
        if done:
            xs = await db.lead_extras.find({"lead_id": lead["id"], "status": "paid"}, {"_id": 0, "title": 1, "amount_inr": 1}).to_list(20)
            base = float((lead.get("payment") or {}).get("quote_inr") or (lead.get("accepted_quote") or {}).get("amount_inr") or (lead.get("quote") or {}).get("amount_inr") or 0)
            out["job"]["breakup"] = _C.vendor_breakup(base, xs)
    if lead["status"] in ("cancelled", "vendor_cancelled", "no_show"):
        out["cancel"] = lead.get("cancel")
    return out


async def _te_sync(rid: str, status: str, summary: str, extra: dict | None = None) -> None:
    """Keep the customer's Tez request in step with the job, using the same timeline entries Tez shows the customer."""
    ts = _now()
    await db.te_requests.update_one({"_id": rid}, {"$set": {"status": status, "updated_at": ts, **(extra or {})}, "$inc": {"version": 1},
                                                   "$push": {"timeline": {"at": ts, "status": status, "actor": "vendor_network", "visible": True, "summary": summary}}})


# ------------------------------------------------------------------ admin
@vendors_router.get("/admin/vendor-checks")
async def vendor_checks(admin: dict = Depends(admin_only)):
    return VENDOR_CHECKS


@vendors_router.get("/admin/te-requests/{rid}/vendors")
async def vendors_for_request(rid: str, admin: dict = Depends(admin_only)):
    """Active vendors, category matches first, with any lead already sent for this request."""
    r = await _request(rid)
    cat = _slug(r.get("category", ""))
    leads = {l["vendor_id"]: l async for l in db.vendor_leads.find({"request_id": rid}, {"_id": 0})}
    out = []
    async for u in db.users.find({"role": "partner", "status": "active", "partner.type": "vendor"}, {"_id": 0, "pin_hash": 0}):
        v = u["partner"].get("vendor") or {}
        l = leads.get(u["id"])
        out.append({"id": u["id"], "business_name": v.get("business_name") or u["name"], "contact": u["name"], "mobile": u["mobile"],
                    "verified": _is_verified(u), "match": cat in (u["partner"].get("categories") or []), "categories": u["partner"].get("categories", []),
                    "service_areas": v.get("service_areas", []), "commission_pct": v.get("commission_pct", 15), "stats": await vendor_stats(u["id"]),
                    "lead": ({"id": l["id"], "status": l["status"], "quote": l.get("quote"), "updates": l.get("updates", [])} if l else None)})
    out.sort(key=lambda x: (not x["match"], not x["verified"], x["business_name"].lower()))
    return out


class SendLeadsIn(BaseModel):
    vendor_ids: List[str] = Field(min_length=1, max_length=10)
    message: str = Field(default="", max_length=300)


async def create_leads(rid: str, vendor_ids: list, actor: str, actor_name: str, message: str = "") -> list:
    """Shared by the admin button and (later) Tez. Only verified, active vendors; one lead per vendor per request."""
    r = await _request(rid)
    if r.get("status") not in OPEN_REQUEST or r.get("approval"):
        raise HTTPException(400, "This request is no longer open for quotes")
    sent = []
    for vid in dict.fromkeys(vendor_ids):
        u = await db.users.find_one({"id": vid, "role": "partner", "status": "active", "partner.type": "vendor"})
        if not u:
            raise HTTPException(404, "Vendor not found or inactive")
        if not _is_verified(u):
            raise HTTPException(400, f"{(u['partner'].get('vendor') or {}).get('business_name') or u['name']} isn't verified yet. Finish their checks first.")
        if await db.vendor_leads.find_one({"request_id": rid, "vendor_id": vid}):
            continue
        lead = {"id": uid(), "request_id": rid, "vendor_id": vid, "status": "open", "message": message.strip(), "quote": None, "updates": [],
                "created_at": now_iso(), "created_by": actor_name}
        await db.vendor_leads.insert_one(lead)
        biz = (u["partner"].get("vendor") or {}).get("business_name") or u["name"]
        await log_event(rid, actor, "rfq_sent", f"Quote requested from {biz}", lead["id"], {"vendor_id": vid})
        await notify(vid, "booking_update", "New quote request", f"{(r.get('category') or '').replace('_', ' ')}: {r.get('description', '')[:90]}", "/partner")
        sent.append(vid)
    return sent


@vendors_router.post("/admin/te-requests/{rid}/vendor-leads")
async def send_leads(rid: str, body: SendLeadsIn, admin: dict = Depends(admin_only)):
    sent = await create_leads(rid, body.vendor_ids, "admin", admin.get("name") or "admin", body.message)
    await audit(admin, "vendor_leads_sent", "te_request", rid, {"vendors": sent})
    return {"sent": len(sent)}


async def _book(lead: dict, via: str, accepted_quote: dict, payment: dict | None) -> None:
    """Make this lead the job for its request: others lose, the customer's request becomes confirmed, an OTP is armed."""
    rid = lead["request_id"]
    u = await db.users.find_one({"id": lead["vendor_id"]}) or {}
    v = (u.get("partner") or {}).get("vendor") or {}
    name = v.get("business_name") or u.get("name")
    code = "VS" + lead["id"].replace("-", "")[:6].upper()
    await db.vendor_leads.update_one({"id": lead["id"]}, {"$set": {"status": "won", "awarded_at": now_iso(), "booking_code": code, "otp": new_otp_state(),
                                                                    "accepted_quote": accepted_quote, **({"payment": payment} if payment else {})}})
    await db.te_requests.update_one({"_id": rid}, {"$set": {"provider": {"name": name, "id": lead["vendor_id"], "kind": "vendor"}}})
    async for o in db.vendor_leads.find({"request_id": rid, "id": {"$ne": lead["id"]}, "status": {"$in": ["open", "quoted"]}}):
        await db.vendor_leads.update_one({"id": o["id"]}, {"$set": {"status": "lost"}})
        await log_event(rid, "system", "quote_lost", "Another provider was chosen", o["id"])
        await notify(o["vendor_id"], "booking_update", "Quote not selected", "Thanks for quoting. This one went to another provider.", "/partner")
    await notify(lead["vendor_id"], "booking_update", "You've been selected", "The job is booked. The customer will give you a code when you arrive to start the work.", "/partner")
    await log_event(rid, "system", "booked", f"Booked with {name} ({code}) via {via}", lead["id"], {"price_inr": (payment or {}).get("amount"), "quote_inr": accepted_quote.get("amount_inr")}, True)


@vendors_router.post("/admin/vendor-leads/{lid}/award")
async def award(lid: str, admin: dict = Depends(admin_only)):
    """Offline path: admin picks a vendor without an in-app payment (for example a deal settled by phone)."""
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Lead not found")
    if lead["status"] != "quoted" or not lead.get("quote"):
        raise HTTPException(400, "Only a vendor who has sent a quote can be awarded the job")
    r = await _request(lead["request_id"])
    if r.get("approval"):
        raise HTTPException(400, "This request already has a customer-approved proposal")
    if await db.vendor_leads.find_one({"request_id": lead["request_id"], "status": {"$in": list(WON_FAMILY)}}):
        raise HTTPException(409, "A vendor has already been awarded this job")
    u = await db.users.find_one({"id": lead["vendor_id"]}) or {}
    v = (u.get("partner") or {}).get("vendor") or {}
    pct = float(v.get("commission_pct", 15))
    await _book(lead, "admin", lead["quote"], None)
    await audit(admin, "vendor_awarded", "te_request", lead["request_id"], {"vendor": lead["vendor_id"], "quote": lead["quote"]["amount_inr"]})
    return {"provider_name": v.get("business_name") or u.get("name"), "vendor_id": lead["vendor_id"], "quote_inr": float(lead["quote"]["amount_inr"]), "commission_pct": pct,
            "suggested_price_inr": customer_price(lead["quote"]["amount_inr"], pct), "description": lead["quote"].get("note", "")}


class ForceStartIn(BaseModel):
    reason: str = Field(min_length=5, max_length=200)


@vendors_router.post("/admin/vendor-leads/{lid}/force-start")
async def force_start(lid: str, body: ForceStartIn, admin: dict = Depends(admin_only)):
    """Start a job without the customer's code (for example the customer can't be reached). Always logged with a reason."""
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead or lead["status"] != "won":
        raise HTTPException(400, "Only a booked job that hasn't started can be started")
    await _start(lead, f"admin override: {body.reason.strip()}", admin.get("name") or "admin")
    await audit(admin, "vendor_force_start", "vendor_lead", lid, {"reason": body.reason})
    return {"ok": True}


async def _start(lead: dict, how: str, who: str) -> None:
    res = await db.vendor_leads.update_one({"id": lead["id"], "status": "won"}, {"$set": {"status": "started", "started_at": now_iso(), "otp.used": True}})
    if not res.modified_count:
        raise HTTPException(409, "This job has already started")
    await _te_sync(lead["request_id"], "in_progress", "Work started")
    await log_event(lead["request_id"], who, "started", f"Work started ({how})", lead["id"], customer_visible=True)
    r = await db.te_requests.find_one({"_id": lead["request_id"]}) or {}
    await notify(r.get("customer_id", ""), "booking_update", "Work has started", "Your provider has started the job.", "/te-requests")


@vendors_router.get("/admin/cases")
async def cases(admin: dict = Depends(admin_only)):
    """Every request that has gone to vendors, with where it stands."""
    out = []
    ids = {l["request_id"] async for l in db.vendor_leads.find({}, {"request_id": 1})} | {e["request_id"] async for e in db.case_events.find({}, {"request_id": 1})}
    for rid in ids:
        r = await db.te_requests.find_one({"_id": rid})
        if not r:
            continue
        leads = await db.vendor_leads.find({"request_id": rid}, {"_id": 0}).to_list(50)
        job = next((l for l in leads if l["status"] in WON_FAMILY), None)
        quoted = [l for l in leads if l["status"] == "quoted"]
        reopened = any(l.get("reopened") and l["status"] == "quoted" for l in leads)
        dead = [l for l in leads if l["status"] in ("cancelled", "vendor_cancelled", "no_show")]
        stage = (job["status"] if job else "reopened" if reopened else "quotes_in" if quoted else "awaiting_quotes" if any(l["status"] == "open" for l in leads)
                 else dead[0]["status"] if dead else "awaiting_quotes" if leads else "no_vendors")
        cust = await db.users.find_one({"id": r.get("customer_id")}, {"name": 1, "mobile": 1}) or {}
        last = await db.case_events.find({"request_id": rid}).sort("at", -1).to_list(1)
        out.append({"request_id": rid, "category": r.get("category"), "description": (r.get("description") or "")[:120], "customer": cust.get("name"),
                    "stage": stage, "vendors": len(leads), "quotes": len(quoted), "price_inr": ((job or {}).get("payment") or {}).get("amount"),
                    "vendor": (r.get("provider") or {}).get("name") if job else None, "last_event": last[0]["summary"] if last else "", "last_at": last[0]["at"] if last else "",
                    "needs_attention": any(l.get("needs_admin") for l in leads) or any((l.get("refund") or {}).get("status") == "pending" for l in leads)})
    out.sort(key=lambda x: x["last_at"], reverse=True)
    return out


@vendors_router.get("/admin/cases/{rid}")
async def case_detail(rid: str, admin: dict = Depends(admin_only)):
    r = await _request(rid)
    cust = await db.users.find_one({"id": r.get("customer_id")}, {"_id": 0, "name": 1, "mobile": 1}) or {}
    home = await db.households.find_one({"id": r.get("home_id")}, {"_id": 0}) or {}
    leads = []
    async for l in db.vendor_leads.find({"request_id": rid}, {"_id": 0}):
        u = await db.users.find_one({"id": l["vendor_id"]}, {"partner": 1, "name": 1, "mobile": 1}) or {}
        v = (u.get("partner") or {}).get("vendor") or {}
        otp = l.pop("otp", None) or {}
        l["extras"] = await db.lead_extras.find({"lead_id": l["id"]}, {"_id": 0}).sort("created_at", 1).to_list(20)
        leads.append({**l, "business_name": v.get("business_name") or u.get("name"), "mobile": u.get("mobile"), "stats": await vendor_stats(l["vendor_id"]),
                      "otp_state": {"used": otp.get("used"), "attempts": otp.get("attempts", 0), "locked": otp.get("attempts", 0) >= OTP_MAX_TRIES} if otp else None})
    events = await db.case_events.find({"request_id": rid}, {"_id": 0}).sort("at", 1).to_list(500)
    return {"request": {"request_id": rid, "category": r.get("category"), "description": r.get("description"), "status": r.get("status"), "urgency": r.get("urgency"),
                        "preferred_time": r.get("preferred_time")}, "customer": cust, "home": home, "leads": leads, "events": events}


# ------------------------------------------------------------------ vendor app
@vendors_router.get("/vendor/leads")
async def my_leads(user: dict = Depends(vendor_only)):
    leads = await db.vendor_leads.find({"vendor_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(200)
    views = [await lead_view(l) for l in leads]
    return {"verified": _is_verified(user), "leads": views, "stats": await vendor_stats(user["id"])}


async def _my_lead(lid: str, user: dict) -> dict:
    lead = await db.vendor_leads.find_one({"id": lid, "vendor_id": user["id"]})
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead


@vendors_router.get("/vendor/leads/{lid}")
async def my_lead(lid: str, user: dict = Depends(vendor_only)):
    return await lead_view(await _my_lead(lid, user))


class QuoteIn(BaseModel):
    amount_inr: float = Field(gt=0, le=1000000)
    note: str = Field(min_length=5, max_length=500)           # what is included
    excluded: str = Field(default="", max_length=300)         # what is not
    available_from: str = Field(default="", max_length=60)
    valid_hours: int = Field(default=48, ge=6, le=168)


@vendors_router.post("/vendor/leads/{lid}/quote")
async def send_quote(lid: str, body: QuoteIn, user: dict = Depends(vendor_only)):
    lead = await _my_lead(lid, user)
    if not _is_verified(user):
        raise HTTPException(403, "Your account is still being verified")
    if lead["status"] not in ("open", "quoted"):
        raise HTTPException(400, "This lead is closed")
    r = await _request(lead["request_id"])
    if r.get("status") not in OPEN_REQUEST or r.get("approval"):
        raise HTTPException(400, "This request is no longer open for quotes")
    quote = {"amount_inr": round(body.amount_inr, 2), "note": body.note.strip(), "excluded": body.excluded.strip(), "available_from": body.available_from.strip(),
             "valid_until": _iso(_now() + timedelta(hours=body.valid_hours)), "at": now_iso()}
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"status": "quoted", "quote": quote}})
    v = (user.get("partner") or {}).get("vendor") or {}
    biz = v.get("business_name") or user["name"]
    await log_event(lead["request_id"], "vendor", "quote", f"{biz} quoted ₹{quote['amount_inr']:,.0f}: {quote['note'][:80]}", lid, {"quote": quote}, True)
    for a in await _admins():
        await notify(a, "booking_update", "Vendor quote received", f"{biz}: ₹{quote['amount_inr']:,.0f} for {(r.get('category') or '').replace('_', ' ')}", "/admin", True, f"vq:{lid}:{quote['amount_inr']}")
    await notify(r.get("customer_id", ""), "booking_update", "You have a new quote", f"{biz} sent a quote for your request.", "/te-requests", True, f"vqc:{lid}:{quote['at']}")
    return await lead_view(await db.vendor_leads.find_one({"id": lid}))


class DeclineIn(BaseModel):
    reason: str = Field(default="", max_length=200)


@vendors_router.post("/vendor/leads/{lid}/decline")
async def decline(lid: str, body: DeclineIn, user: dict = Depends(vendor_only)):
    lead = await _my_lead(lid, user)
    if lead["status"] not in ("open", "quoted"):
        raise HTTPException(400, "This lead is closed")
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"status": "declined", "decline_reason": body.reason.strip(), "declined_at": now_iso()}})
    await log_event(lead["request_id"], "vendor", "declined", "Vendor declined" + (f": {body.reason.strip()}" if body.reason.strip() else ""), lid)
    return await lead_view(await db.vendor_leads.find_one({"id": lid}))


class StartIn(BaseModel):
    otp: str = Field(pattern=r"^\d{6}$")


@vendors_router.post("/vendor/leads/{lid}/start")
async def start_job(lid: str, body: StartIn, user: dict = Depends(vendor_only)):
    """The customer reads out a one-time code at the door. Five wrong tries lock it until the customer makes a new one."""
    lead = await _my_lead(lid, user)
    if lead["status"] != "won":
        raise HTTPException(400, "This job can't be started right now")
    otp = lead.get("otp") or {}
    if otp.get("attempts", 0) >= OTP_MAX_TRIES:
        raise HTTPException(423, "Too many wrong codes. Ask the customer to generate a new one, or contact TezHelp.")
    exp = _parse(otp.get("expires_at"))
    if exp and exp < _now():
        raise HTTPException(410, "This code has expired. Ask the customer to generate a new one.")
    if not hmac.compare_digest(body.otp, otp_code(lid, int(otp.get("counter", 1)))):
        res = await db.vendor_leads.find_one_and_update({"id": lid}, {"$inc": {"otp.attempts": 1}}, return_document=True)
        tries = (res.get("otp") or {}).get("attempts", 0)
        await log_event(lead["request_id"], "vendor", "otp_failed", f"Wrong start code ({tries}/{OTP_MAX_TRIES})", lid)
        if tries >= OTP_MAX_TRIES:
            await db.vendor_leads.update_one({"id": lid}, {"$set": {"needs_admin": True}})
            for a in await _admins():
                await notify(a, "booking_update", "Start code locked", "A vendor entered the wrong start code 5 times.", "/admin")
        raise HTTPException(400, "That code isn't right." + ("" if tries < OTP_MAX_TRIES else " It is now locked."))
    await _start(lead, "customer code", "vendor")
    return await lead_view(await db.vendor_leads.find_one({"id": lid}))


class UpdateIn(BaseModel):
    text: str = Field(min_length=2, max_length=400)
    done: bool = False


@vendors_router.post("/vendor/leads/{lid}/update")
async def post_update(lid: str, body: UpdateIn, user: dict = Depends(vendor_only)):
    """Progress message on a job. `done` finishes the work; it needs the job to have been started with the customer's code."""
    lead = await _my_lead(lid, user)
    if lead["status"] not in ("won", "started", "redo_requested"):
        raise HTTPException(400, "You can post updates once you've been selected and until the work is done")
    if body.done and lead["status"] == "won":
        raise HTTPException(400, "Start the job with the customer's code before marking it done")
    if body.done and await db.lead_extras.count_documents({"lead_id": lid, "status": {"$in": ["pending_admin", "pending_customer"]}}):
        raise HTTPException(400, "Extra work is still waiting for approval. Cancel it or wait for the customer before you finish.")
    upd: dict = {"$push": {"updates": {"at": now_iso(), "text": body.text.strip(), "done": body.done}}}
    redo = lead["status"] == "redo_requested"
    if body.done:
        upd["$set"] = {"status": "work_done", "done_at": now_iso(), "needs_admin": False}
        if redo:
            upd["$set"]["redo_done_at"] = now_iso()
    await db.vendor_leads.update_one({"id": lid}, upd)
    v = (user.get("partner") or {}).get("vendor") or {}
    biz = v.get("business_name") or user["name"]
    rid = lead["request_id"]
    r = await db.te_requests.find_one({"_id": rid}) or {}
    if body.done:
        await _te_sync(rid, "completed", "Work completed")
        await log_event(rid, "vendor", "work_done", ("Re-do finished: " if redo else "Work marked done: ") + body.text.strip()[:100], lid, customer_visible=True)
        await notify(r.get("customer_id", ""), "booking_update", "Work is done", "Please confirm it and leave feedback. You can ask for a re-do for 24 hours.", "/te-requests")
    else:
        await log_event(rid, "vendor", "update", body.text.strip()[:120], lid, customer_visible=True)
    for a in await _admins():
        await notify(a, "booking_update", "Vendor marked work done" if body.done else "Vendor update", f"{biz}: {body.text.strip()[:100]}", "/admin")
    return await lead_view(await db.vendor_leads.find_one({"id": lid}))


# ------------------------------------------------------------------ customer: compare, pay, job, feedback, re-do
async def _my_request(rid: str, user: dict) -> dict:
    r = await db.te_requests.find_one({"_id": rid, "customer_id": user["id"]})
    if not r:
        raise HTTPException(404, "Request not found")
    return r


def _recommend(cards: list[dict]) -> tuple[str | None, list[str]]:
    """Plain scoring: price, then rating and completion once there is enough history. The AI may explain it but never changes it."""
    if len(cards) < 2:
        return None, []
    lo, hi = min(c["price_inr"] for c in cards), max(c["price_inr"] for c in cards)

    def score(c):
        s = c["stats"]
        price = 1.0 if hi == lo else 1 - (c["price_inr"] - lo) / (hi - lo)
        rating = (s["rating"] / 5) if s["rating"] is not None and s["reviews"] >= 3 else 0.6
        comp = (s["completion_rate"] / 100) if s["completion_rate"] is not None else 0.8
        return 0.5 * price + 0.3 * rating + 0.2 * comp
    best = max(cards, key=score)
    reasons = []
    if best["price_inr"] == lo:
        reasons.append("lowest price")
    if best["stats"]["rating"] is not None and best["stats"]["reviews"] >= 3:
        reasons.append(f"rated {best['stats']['rating']} from {best['stats']['reviews']} reviews")
    if best["stats"]["completion_rate"] is not None:
        reasons.append(f"{best['stats']['completion_rate']}% of jobs completed")
    return best["lead_id"], reasons


async def _card(l: dict) -> dict:
    u = await db.users.find_one({"id": l["vendor_id"]}, {"partner": 1, "name": 1}) or {}
    v = (u.get("partner") or {}).get("vendor") or {}
    q = l["quote"]
    exp = _parse(q.get("valid_until"))
    return {"lead_id": l["id"], "vendor_name": v.get("business_name") or u.get("name"), "about": v.get("about", ""), "years_in_business": v.get("years_in_business"),
            "price_inr": customer_price(q["amount_inr"], await vendor_margin(l["vendor_id"])), "scope_included": q.get("note", ""), "scope_excluded": q.get("excluded", ""),
            "available_from": q.get("available_from", ""), "valid_until": q.get("valid_until"), "expired": bool(exp and exp < _now()),
            "stats": await vendor_stats(l["vendor_id"]), "redo_hours": REDO_HOURS}


async def job_view_for_customer(l: dict, with_otp: bool) -> dict:
    u = await db.users.find_one({"id": l["vendor_id"]}, {"partner": 1, "name": 1}) or {}
    v = (u.get("partner") or {}).get("vendor") or {}
    otp = l.get("otp") or {}
    done_at = _parse(l.get("done_at"))
    redo_until = (done_at + timedelta(hours=REDO_HOURS)) if done_at else None
    out = {"lead_id": l["id"], "booking_code": l.get("booking_code"), "status": l["status"], "vendor_name": v.get("business_name") or u.get("name"),
           "price_inr": (l.get("payment") or {}).get("amount"), "paid": bool(l.get("payment")), "scope_included": (l.get("accepted_quote") or {}).get("note", ""),
           "scope_excluded": (l.get("accepted_quote") or {}).get("excluded", ""), "available_from": (l.get("accepted_quote") or {}).get("available_from", ""),
           "stats": await vendor_stats(l["vendor_id"]), "started_at": l.get("started_at"), "done_at": l.get("done_at"),
           "redo_until": _iso(redo_until) if redo_until else None, "can_redo": bool(redo_until and redo_until > _now() and l["status"] in ("work_done", "confirmed")),
           "redo_count": l.get("redo_count", 0), "feedback": l.get("feedback"), "can_feedback": l["status"] in ("work_done", "confirmed") and not l.get("feedback"),
           "can_confirm": l["status"] == "work_done", "otp": None, "otp_locked": False,
           "crew_name": l.get("crew_name"), "crew_photo": l.get("crew_photo"), "progress": l.get("progress"), "photos": l.get("photos") or [],
           "schedule": l.get("schedule"), "proposal": l.get("schedule_proposal"), "can_cancel": l["status"] == "won", "can_schedule": l["status"] in ("won", "redo_requested"),
           "events": [e async for e in db.case_events.find({"lead_id": l["id"], "customer_visible": True}, {"_id": 0, "at": 1, "summary": 1}).sort("at", 1)]}
    if with_otp and l["status"] == "won":
        exp = _parse(otp.get("expires_at"))
        out["otp_locked"] = otp.get("attempts", 0) >= OTP_MAX_TRIES
        out["otp_expired"] = bool(exp and exp < _now())
        out["otp"] = otp_code(l["id"], int(otp.get("counter", 1))) if not out["otp_locked"] and not out["otp_expired"] else None
    return out


@vendors_router.get("/te/requests/{rid}/quotes")
async def my_quotes(rid: str, user: dict = Depends(current_user)):
    req = await _my_request(rid, user)
    leads = await db.vendor_leads.find({"request_id": rid}, {"_id": 0}).to_list(50)
    job = next((l for l in leads if l["status"] in WON_FAMILY), None)
    if not job and req.get("status") in REQUEST_DONE:           # cancelled or closed: nothing to compare or pay
        return {"quotes": [], "job": None, "recommended": None, "reasons": [], "waiting": 0, "closed": [], "reopened": False}
    if job:
        return {"quotes": [], "job": await job_view_for_customer(job, True), "recommended": None, "reasons": [], "waiting": 0, "closed": [], "reopened": False}
    closed = [{"vendor_name": (await _card(l))["vendor_name"] if l.get("quote") else "", "status": l["status"], "reason": (l.get("cancel") or {}).get("reason"), "refund": l.get("refund"), "by": (l.get("cancel") or {}).get("by")}
              for l in leads if l["status"] in ("cancelled", "vendor_cancelled", "no_show")]
    cards = [await _card(l) for l in leads if l["status"] == "quoted" and l.get("quote")]
    live = [c for c in cards if not c["expired"]]
    rec, reasons = _recommend(live)
    lowest = min((c["price_inr"] for c in live), default=None)
    for c in cards:
        c["tags"] = [t for t, ok in (("Lowest price", c["price_inr"] == lowest and len(live) > 1), ("Recommended", c["lead_id"] == rec)) if ok]
    cards.sort(key=lambda c: (c["expired"], c["price_inr"]))
    return {"quotes": cards, "job": None, "recommended": rec, "reasons": reasons, "waiting": sum(1 for l in leads if l["status"] == "open"), "closed": closed,
            "reopened": any(l.get("reopened") and l["status"] == "quoted" for l in leads)}


@vendors_router.post("/te/quotes/{lid}/pay")
async def pay_quote(lid: str, user: dict = Depends(current_user)):
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Quote not found")
    r = await _my_request(lead["request_id"], user)
    if r.get("status") in REQUEST_DONE:
        raise HTTPException(409, "This request is closed, so it can't be booked.")
    if lead["status"] != "quoted" or not lead.get("quote"):
        raise HTTPException(409, "This quote is no longer available")
    if await db.vendor_leads.find_one({"request_id": lead["request_id"], "status": {"$in": list(WON_FAMILY)}}):
        raise HTTPException(409, "You've already booked a provider for this request")
    exp = _parse(lead["quote"].get("valid_until"))
    if exp and exp < _now():
        raise HTTPException(410, "This quote has expired. Ask the provider to refresh it.")
    amount = customer_price(lead["quote"]["amount_inr"], await vendor_margin(lead["vendor_id"]))
    try:
        from backend.server import checkout_payload, create_order
    except ModuleNotFoundError:
        from server import checkout_payload, create_order
    order = await create_order(user, "vendor_quote", lid, float(amount), f"vq:{lid}:{lead['quote']['at']}", f"{(r.get('category') or 'Service').replace('_', ' ').title()} booking")
    if order.get("intent") is None:
        await db.orders.update_one({"id": order["id"]}, {"$set": {"intent": {"lead_id": lid, "quote": lead["quote"], "amount": amount}}})
    await log_event(lead["request_id"], "customer", "pay_started", f"Customer started payment of ₹{amount:,}", lid)
    return {"payment": checkout_payload(order, user), "amount_inr": amount}


async def apply_quote_order(order: dict) -> dict:
    """After a VERIFIED payment. Idempotent. If another provider was already booked, the payment is flagged for refund instead."""
    intent = order.get("intent") or {}
    lead = await db.vendor_leads.find_one({"id": intent.get("lead_id")})
    if not lead:
        raise HTTPException(404, "Quote not found")
    rid = lead["request_id"]
    if (lead.get("payment") or {}).get("order_id") == order["id"]:
        return {"lead_id": lead["id"], "status": lead["status"]}
    other = await db.vendor_leads.find_one({"request_id": rid, "status": {"$in": list(WON_FAMILY)}})
    if other or lead["status"] != "quoted":
        await db.orders.update_one({"id": order["id"]}, {"$set": {"refund_needed": True}})
        await log_event(rid, "system", "refund_needed", f"Payment of ₹{order['amount']:,.0f} arrived but the job was already booked elsewhere. Refund needed.", lead["id"], {"order_id": order["id"]})
        for a in await _admins():
            await notify(a, "payment", "Refund needed", f"A payment for {rid} arrived after another provider was booked.", "/admin")
        return {"lead_id": lead["id"], "status": "refund_needed"}
    payment = {"order_id": order["id"], "amount": order["amount"], "quote_inr": intent["quote"]["amount_inr"], "paid_at": now_iso()}
    await db.te_requests.update_one({"_id": rid}, {"$set": {"approval": {"approved_at": _now(), "approved_by": order["user_id"], "channel": "vendor_quote_payment", "lead_id": lead["id"], "amount_minor": int(order["amount"] * 100)}}})
    await _book(lead, "customer payment", intent["quote"], payment)
    await _te_sync(rid, "confirmed", "Booked and paid")
    return {"lead_id": lead["id"], "status": "won"}


async def _my_job(lid: str, user: dict) -> dict:
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Job not found")
    await _my_request(lead["request_id"], user)
    if lead["status"] not in WON_FAMILY:
        raise HTTPException(409, "This job isn't booked")
    return lead


@vendors_router.post("/te/jobs/{lid}/otp/regenerate")
async def regenerate_otp(lid: str, user: dict = Depends(current_user)):
    lead = await _my_job(lid, user)
    if lead["status"] != "won":
        raise HTTPException(409, "The job has already started")
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"otp": new_otp_state(lead.get("otp")), "needs_admin": False}})
    await log_event(lead["request_id"], "customer", "otp_regenerated", "Customer generated a new start code", lid)
    return await job_view_for_customer(await db.vendor_leads.find_one({"id": lid}), True)


@vendors_router.post("/te/jobs/{lid}/confirm")
async def confirm_job(lid: str, user: dict = Depends(current_user)):
    lead = await _my_job(lid, user)
    if lead["status"] != "work_done":
        raise HTTPException(409, "There's nothing to confirm yet")
    await db.vendor_leads.update_one({"id": lid, "status": "work_done"}, {"$set": {"status": "confirmed", "confirmed_at": now_iso()}})
    await _te_sync(lead["request_id"], "completed", "You confirmed the work")
    await log_event(lead["request_id"], "customer", "confirmed", "Customer confirmed the work is complete", lid, customer_visible=True)
    return await job_view_for_customer(await db.vendor_leads.find_one({"id": lid}), True)


class FeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    tags: List[str] = []
    comment: str = Field(default="", max_length=500)


@vendors_router.post("/te/jobs/{lid}/feedback")
async def give_feedback(lid: str, body: FeedbackIn, user: dict = Depends(current_user)):
    lead = await _my_job(lid, user)
    if lead["status"] not in ("work_done", "confirmed"):
        raise HTTPException(409, "You can leave feedback once the work is done")
    fb = {"rating": body.rating, "tags": sorted({t for t in body.tags if t in FEEDBACK_TAGS}), "comment": body.comment.strip(), "at": now_iso()}
    res = await db.vendor_leads.update_one({"id": lid, "feedback": {"$exists": False}}, {"$set": {"feedback": fb}})
    if not res.modified_count:
        raise HTTPException(409, "You've already left feedback for this job")
    await log_event(lead["request_id"], "customer", "feedback", f"Customer rated {body.rating}/5" + (f": {fb['comment'][:80]}" if fb["comment"] else ""), lid, {"tags": fb["tags"]})
    return await job_view_for_customer(await db.vendor_leads.find_one({"id": lid}), True)


class RedoIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300)


@vendors_router.post("/te/jobs/{lid}/redo")
async def request_redo(lid: str, body: RedoIn, user: dict = Depends(current_user)):
    lead = await _my_job(lid, user)
    if (lead.get("warranty") or {}).get("status") != "triage":
        raise HTTPException(409, "Tell Tez what's wrong first. Tez will try to fix it, and arrange a free re-visit if it can't.")
    done_at = _parse(lead.get("done_at"))
    if lead["status"] not in ("work_done", "confirmed") or not done_at:
        raise HTTPException(409, "A re-do can only be requested after the work is done")
    if done_at + timedelta(hours=REDO_HOURS) < _now():
        raise HTTPException(410, "The 24-hour re-do window has ended. Please contact TezHelp.")
    res = await db.vendor_leads.update_one({"id": lid, "status": {"$in": ["work_done", "confirmed"]}},
                                           {"$set": {"status": "redo_requested", "redo_reason": body.reason.strip(), "redo_at": now_iso(), "needs_admin": True}, "$inc": {"redo_count": 1}})
    if not res.modified_count:
        raise HTTPException(409, "A re-do is already requested")
    rid = lead["request_id"]
    await _te_sync(rid, "in_progress", "Re-do requested")
    await log_event(rid, "customer", "redo_requested", f"Customer asked for a re-do: {body.reason.strip()[:120]}", lid, customer_visible=True)
    await notify(lead["vendor_id"], "booking_update", "Re-do requested", body.reason.strip()[:100], "/partner")
    for a in await _admins():
        await notify(a, "booking_update", "Re-do requested", f"{rid}: {body.reason.strip()[:100]}", "/admin")
    return await job_view_for_customer(await db.vendor_leads.find_one({"id": lid}), True)
