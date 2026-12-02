"""Vendors: vetted service businesses that quote for requests TezHelp's own team and membership don't cover.

Flow: a Tez request needs something outside the membership -> admin sends it to verified vendors of that category ("leads") ->
each vendor quotes or declines in the partner app -> admin awards one, which sets the provider on the request and suggests a
customer price (quote + TezHelp margin) -> the normal proposal / customer approval flow takes over.
Vendors never see a customer's phone number or exact address until they have been awarded the job.
"""
import re
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only, VENDOR_CHECKS
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only, VENDOR_CHECKS

vendors_router = APIRouter(prefix="/api")

OPEN_REQUEST = {"submitted", "under_review", "clarification_required", "sourcing", "quote_pending", "proposal_ready", "awaiting_customer_approval"}


async def vendor_only(user: dict = Depends(partner_only)) -> dict:
    if (user.get("partner") or {}).get("type") != "vendor":
        raise HTTPException(403, "Vendors only")
    return user


def _is_verified(u: dict) -> bool:
    return ((u.get("partner") or {}).get("vendor") or {}).get("verification", {}).get("status") == "verified"


def _slug(c: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (c or "").strip().lower()).strip("_")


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
    """What the vendor may see. Contact details and the exact address appear only once the lead is won."""
    r = await db.te_requests.find_one({"_id": lead["request_id"]}) or {}
    home = await db.households.find_one({"id": r.get("home_id")}, {"_id": 0}) or {}
    won = lead["status"] in ("won", "work_done")
    out = {"id": lead["id"], "status": lead["status"], "category": r.get("category", ""), "subcategory": r.get("subcategory"),
           "description": r.get("description", ""), "urgency": r.get("urgency", "normal"), "preferred_time": r.get("preferred_time"),
           "area": _area(home), "created_at": lead.get("created_at"), "quote": lead.get("quote"), "updates": lead.get("updates", []),
           "request_closed": (r.get("status") not in OPEN_REQUEST) and not won}
    if won:
        cust = await db.users.find_one({"id": r.get("customer_id")}, {"_id": 0, "name": 1, "mobile": 1}) or {}
        out["job"] = {"customer_name": cust.get("name"), "customer_mobile": cust.get("mobile"),
                      "address": ", ".join(x for x in (home.get("flat"), home.get("society"), home.get("address"), home.get("locality"), home.get("city"), home.get("pincode")) if x),
                      "access_instructions": home.get("access_instructions", ""), "scheduled_for": r.get("scheduled_for")}
    return out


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
                    "service_areas": v.get("service_areas", []), "commission_pct": v.get("commission_pct", 15),
                    "lead": ({"id": l["id"], "status": l["status"], "quote": l.get("quote"), "updates": l.get("updates", [])} if l else None)})
    out.sort(key=lambda x: (not x["match"], not x["verified"], x["business_name"].lower()))
    return out


class SendLeadsIn(BaseModel):
    vendor_ids: List[str] = Field(min_length=1, max_length=10)
    message: str = Field(default="", max_length=300)


@vendors_router.post("/admin/te-requests/{rid}/vendor-leads")
async def send_leads(rid: str, body: SendLeadsIn, admin: dict = Depends(admin_only)):
    r = await _request(rid)
    if r.get("status") not in OPEN_REQUEST or r.get("approval"):
        raise HTTPException(400, "This request is no longer open for quotes")
    sent = []
    for vid in dict.fromkeys(body.vendor_ids):
        u = await db.users.find_one({"id": vid, "role": "partner", "status": "active", "partner.type": "vendor"})
        if not u:
            raise HTTPException(404, "Vendor not found or inactive")
        if not _is_verified(u):
            raise HTTPException(400, f"{(u['partner'].get('vendor') or {}).get('business_name') or u['name']} isn't verified yet. Finish their checks first.")
        if await db.vendor_leads.find_one({"request_id": rid, "vendor_id": vid}):
            continue
        lead = {"id": uid(), "request_id": rid, "vendor_id": vid, "status": "open", "message": body.message.strip(), "quote": None, "updates": [],
                "created_at": now_iso(), "created_by": admin.get("name")}
        await db.vendor_leads.insert_one(lead)
        await notify(vid, "booking_update", "New quote request", f"{(r.get('category') or '').replace('_', ' ')}: {r.get('description', '')[:90]}", "/partner")
        sent.append(vid)
    await audit(admin, "vendor_leads_sent", "te_request", rid, {"vendors": sent})
    return {"sent": len(sent)}


@vendors_router.post("/admin/vendor-leads/{lid}/award")
async def award(lid: str, admin: dict = Depends(admin_only)):
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Lead not found")
    if lead["status"] != "quoted" or not lead.get("quote"):
        raise HTTPException(400, "Only a vendor who has sent a quote can be awarded the job")
    r = await _request(lead["request_id"])
    if r.get("approval"):
        raise HTTPException(400, "This request already has a customer-approved proposal")
    if await db.vendor_leads.find_one({"request_id": lead["request_id"], "status": {"$in": ["won", "work_done"]}}):
        raise HTTPException(409, "A vendor has already been awarded this job")
    u = await db.users.find_one({"id": lead["vendor_id"]}) or {}
    v = (u.get("partner") or {}).get("vendor") or {}
    name = v.get("business_name") or u.get("name")
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"status": "won", "awarded_at": now_iso()}})
    await db.te_requests.update_one({"_id": lead["request_id"]}, {"$set": {"provider": {"name": name, "id": lead["vendor_id"], "kind": "vendor"}}})
    async for o in db.vendor_leads.find({"request_id": lead["request_id"], "id": {"$ne": lid}, "status": {"$in": ["open", "quoted"]}}):
        await db.vendor_leads.update_one({"id": o["id"]}, {"$set": {"status": "lost"}})
        await notify(o["vendor_id"], "booking_update", "Quote not selected", "Thanks for quoting. This one went to another provider.", "/partner")
    await notify(lead["vendor_id"], "booking_update", "You've been selected", "TezHelp will confirm the job with the customer shortly. Check the lead for details.", "/partner")
    await audit(admin, "vendor_awarded", "te_request", lead["request_id"], {"vendor": lead["vendor_id"], "quote": lead["quote"]["amount_inr"]})
    pct = float(v.get("commission_pct", 15))
    q = Decimal(str(lead["quote"]["amount_inr"]))
    suggested = (q * (Decimal(100) + Decimal(str(pct))) / Decimal(100)).quantize(Decimal("1"))
    return {"provider_name": name, "vendor_id": lead["vendor_id"], "quote_inr": float(q), "commission_pct": pct, "suggested_price_inr": int(suggested),
            "description": lead["quote"].get("note", "")}


# ------------------------------------------------------------------ vendor app
@vendors_router.get("/vendor/leads")
async def my_leads(user: dict = Depends(vendor_only)):
    leads = await db.vendor_leads.find({"vendor_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(200)
    views = [await lead_view(l) for l in leads]
    return {"verified": _is_verified(user), "leads": views}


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
    note: str = Field(min_length=5, max_length=500)
    available_from: str = Field(default="", max_length=60)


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
    quote = {"amount_inr": round(body.amount_inr, 2), "note": body.note.strip(), "available_from": body.available_from.strip(), "at": now_iso()}
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"status": "quoted", "quote": quote}})
    v = (user.get("partner") or {}).get("vendor") or {}
    for a in await _admins():
        await notify(a, "booking_update", "Vendor quote received", f"{v.get('business_name') or user['name']}: ₹{quote['amount_inr']:,.0f} for {(r.get('category') or '').replace('_', ' ')}", "/admin", True, f"vq:{lid}:{quote['amount_inr']}")
    return await lead_view(await db.vendor_leads.find_one({"id": lid}))


class DeclineIn(BaseModel):
    reason: str = Field(default="", max_length=200)


@vendors_router.post("/vendor/leads/{lid}/decline")
async def decline(lid: str, body: DeclineIn, user: dict = Depends(vendor_only)):
    lead = await _my_lead(lid, user)
    if lead["status"] not in ("open", "quoted"):
        raise HTTPException(400, "This lead is closed")
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"status": "declined", "decline_reason": body.reason.strip()}})
    return await lead_view(await db.vendor_leads.find_one({"id": lid}))


class UpdateIn(BaseModel):
    text: str = Field(min_length=2, max_length=400)
    done: bool = False


@vendors_router.post("/vendor/leads/{lid}/update")
async def post_update(lid: str, body: UpdateIn, user: dict = Depends(vendor_only)):
    """Progress message on an awarded job. `done` tells TezHelp the work is finished; the team closes the request."""
    lead = await _my_lead(lid, user)
    if lead["status"] != "won":
        raise HTTPException(400, "You can post updates once you've been awarded the job")
    upd = {"$push": {"updates": {"at": now_iso(), "text": body.text.strip(), "done": body.done}}}
    if body.done:
        upd["$set"] = {"status": "work_done", "done_at": now_iso()}
    await db.vendor_leads.update_one({"id": lid}, upd)
    v = (user.get("partner") or {}).get("vendor") or {}
    for a in await _admins():
        await notify(a, "booking_update", "Vendor marked work done" if body.done else "Vendor update", f"{v.get('business_name') or user['name']}: {body.text.strip()[:100]}", "/admin")
    return await lead_view(await db.vendor_leads.find_one({"id": lid}))
