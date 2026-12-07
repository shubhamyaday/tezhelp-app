"""Enquiries from offices on the public 'TezHelp for offices' page. Saved for the team to call back; nothing is sent to the visitor."""
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only

office_leads_router = APIRouter(prefix="/api")

SIZES = ("1-10", "11-25", "26-60", "60+")
SEGMENTS = ("Office", "Housing society or apartment", "Mall or retail", "Commercial building", "Clinic, school or other")
NEEDS = ("daily_cleaning", "washrooms", "pantry", "deep_clean", "pest", "helpers", "not_sure")
STATUSES = ("new", "called", "site_visit", "trial", "won", "lost")


class OfficeEnquiryIn(BaseModel):
    company: str = Field(min_length=2, max_length=80)
    contact_name: str = Field(min_length=2, max_length=60)
    mobile: str
    area: str = Field(min_length=2, max_length=80)
    size: str = "11-25"
    needs: list[str] = []
    note: str = Field(default="", max_length=400)
    email: str = Field(default="", max_length=80)
    segment: str = "Office"
    plan: str = Field(default="", max_length=40)
    estimate: str = Field(default="", max_length=300)

    @field_validator("segment")
    @classmethod
    def _segment(cls, v: str) -> str:
        return v if v in SEGMENTS else "Office"

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = (v or "").strip()
        if v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("Enter a valid email address or leave it empty")
        return v

    @field_validator("mobile")
    @classmethod
    def _mobile(cls, v: str) -> str:
        d = re.sub(r"\D", "", v or "")
        d = d[-10:] if len(d) > 10 else d
        if not re.fullmatch(r"[6-9]\d{9}", d):
            raise ValueError("Enter a valid 10 digit mobile number")
        return d

    @field_validator("size")
    @classmethod
    def _size(cls, v: str) -> str:
        if v not in SIZES:
            raise ValueError("Choose the size of your team")
        return v

    @field_validator("needs")
    @classmethod
    def _needs(cls, v: list[str]) -> list[str]:
        return [n for n in dict.fromkeys(v) if n in NEEDS]


@office_leads_router.post("/offices/enquiry")
async def enquire(body: OfficeEnquiryIn, request: Request):
    rate_limit(request, "office-enquiry", 5, 3600)
    since = (now() - timedelta(hours=24)).isoformat()
    dup = await db.office_leads.find_one({"mobile": body.mobile, "created_at": {"$gte": since}})
    if dup:
        return {"ok": True, "id": dup["id"], "message": "We already have your request. We will call you soon."}
    doc = {"id": uid(), "status": "new", "created_at": now_iso(), "notes": [], **body.model_dump()}
    await db.office_leads.insert_one(doc)
    return {"ok": True, "id": doc["id"], "message": "Thank you. We will call you within one working day."}


@office_leads_router.get("/admin/office-leads")
async def list_leads(user: dict = Depends(admin_only)):
    rows = await db.office_leads.find({}, {"_id": 0}).sort("created_at", -1).to_list(500)
    return {"leads": rows, "statuses": list(STATUSES)}


class LeadUpdateIn(BaseModel):
    status: Optional[str] = None
    note: Optional[str] = Field(default=None, max_length=300)


@office_leads_router.post("/admin/office-leads/{lid}")
async def update_lead(lid: str, body: LeadUpdateIn, user: dict = Depends(admin_only)):
    lead = await db.office_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Enquiry not found")
    sets, push = {}, {}
    if body.status:
        if body.status not in STATUSES:
            raise HTTPException(400, "Unknown status")
        sets["status"] = body.status
    if body.note and body.note.strip():
        push["notes"] = {"at": now_iso(), "by": user.get("name") or "Admin", "text": body.note.strip()}
    if not sets and not push:
        raise HTTPException(400, "Nothing to update")
    upd = {}
    if sets:
        upd["$set"] = sets
    if push:
        upd["$push"] = push
    await db.office_leads.update_one({"id": lid}, upd)
    return {"ok": True}
