"""Office clients, their sites and the staff who serve them. Admin manages everything; a partner only sees the sites they are assigned to."""
import re
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only
    from backend import contact as C
    from backend.geo import clean_map_link, with_pin
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only
    import contact as C
    from geo import clean_map_link, with_pin

b2b_router = APIRouter(prefix="/api")

CLIENT_STATUS = ("prospect", "trial", "active", "paused", "ended")
LIVE_STATUS = ("trial", "active")            # partners see sites of these clients only
PLANS = ("Free", "Basic", "Standard", "Pro", "Custom")
STAFF_ROLES = ("cleaner", "technician", "supervisor")
GSTIN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _txt(v: str, n: int) -> str:
    return " ".join((v or "").split())[:n]


class ClientIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    contact_name: str = Field(default="", max_length=60)
    mobile: str = ""
    email: str = Field(default="", max_length=80)
    gst_no: str = Field(default="", max_length=15)
    billing_address: str = Field(default="", max_length=300)
    status: str = "prospect"
    plan: str = "Standard"
    monthly_fee: float = Field(default=0, ge=0, le=10_000_000)      # per month, before GST
    start_date: str = ""
    notes: str = Field(default="", max_length=600)

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        if v not in CLIENT_STATUS:
            raise ValueError("Unknown client status")
        return v

    @field_validator("plan")
    @classmethod
    def _plan(cls, v):
        if v not in PLANS:
            raise ValueError("Unknown plan")
        return v

    @field_validator("gst_no")
    @classmethod
    def _gst(cls, v):
        v = (v or "").strip().upper()
        if v and not GSTIN.match(v):
            raise ValueError("That GST number does not look right. It has 15 characters, like 06ABCDE1234F1Z5.")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        v = (v or "").strip()
        if v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("Enter a valid email address or leave it empty")
        return v

    @field_validator("start_date")
    @classmethod
    def _start(cls, v):
        if v:
            try:
                date.fromisoformat(v)
            except ValueError:
                raise ValueError("Start date must look like 2026-12-31")
        return v


class Shift(BaseModel):
    days: List[int] = [0, 1, 2, 3, 4, 5]          # 0 = Monday
    start: str = "09:00"
    end: str = "13:00"

    @field_validator("days")
    @classmethod
    def _days(cls, v):
        d = sorted({int(x) for x in v})
        if not d or any(x < 0 or x > 6 for x in d):
            raise ValueError("Choose at least one working day")
        return d

    @field_validator("start", "end")
    @classmethod
    def _t(cls, v):
        if not HHMM.match(v):
            raise ValueError("Use 24 hour times like 09:00")
        return v

    @model_validator(mode="after")
    def _order(self):
        if self.end <= self.start:
            raise ValueError("The shift must end after it starts, on the same day")
        return self


class OnSite(BaseModel):
    name: str = Field(default="", max_length=60)
    mobile: str = ""


class SiteIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    address: str = Field(min_length=5, max_length=300)
    city: str = Field(default="Gurgaon", max_length=60)
    map_link: str = ""
    area_sqft: int = Field(default=0, ge=0, le=1_000_000)
    ac_count: int = Field(default=0, ge=0, le=500)
    washrooms: int = Field(default=0, ge=0, le=200)
    access_instructions: str = Field(default="", max_length=400)
    on_site: OnSite = OnSite()
    shift: Shift = Shift()
    status: str = "active"

    @field_validator("map_link")
    @classmethod
    def _map(cls, v):
        return clean_map_link(v)

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        if v not in ("active", "inactive"):
            raise ValueError("Unknown site status")
        return v


class AssignIn(BaseModel):
    partner_id: str
    role: str = "cleaner"

    @field_validator("role")
    @classmethod
    def _role(cls, v):
        if v not in STAFF_ROLES:
            raise ValueError("Role must be cleaner, technician or supervisor")
        return v


def _client_doc(b: ClientIn) -> dict:
    d = b.model_dump()
    d["name"] = _txt(d["name"], 100)
    d["mobile"] = normalize_mobile(d["mobile"]) if d["mobile"].strip() else ""
    return d


def _site_doc(b: SiteIn) -> dict:
    d = b.model_dump()
    d["on_site"]["mobile"] = normalize_mobile(d["on_site"]["mobile"]) if d["on_site"]["mobile"].strip() else ""
    return with_pin(d)


async def _staff_names(ids: set) -> dict:
    if not ids:
        return {}
    return {u["id"]: u async for u in db.users.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "name": 1, "mobile": 1, "status": 1})}


async def _site_view(s: dict) -> dict:
    names = await _staff_names({x["partner_id"] for x in s.get("staff", [])})
    staff = [{**x, "name": (names.get(x["partner_id"]) or {}).get("name", "Removed"), "mobile": (names.get(x["partner_id"]) or {}).get("mobile", "")} for x in s.get("staff", [])]
    return {**s, "staff": staff, "map_url": C.map_url(s)}


# ---------------------------------------------------------------- admin: clients
@b2b_router.get("/admin/b2b/clients")
async def list_clients(admin: dict = Depends(admin_only)):
    clients = await db.b2b_clients.find({}, {"_id": 0}).sort("created_at", -1).to_list(1000)
    counts: dict = {}
    async for s in db.b2b_sites.find({"status": "active"}, {"client_id": 1, "staff": 1}):
        c = counts.setdefault(s["client_id"], {"sites": 0, "staff": set()})
        c["sites"] += 1
        c["staff"].update(x["partner_id"] for x in s.get("staff", []))
    return [{**c, "site_count": counts.get(c["id"], {}).get("sites", 0), "staff_count": len(counts.get(c["id"], {}).get("staff", ()))} for c in clients]


@b2b_router.post("/admin/b2b/clients")
async def create_client(body: ClientIn, admin: dict = Depends(admin_only)):
    d = _client_doc(body)
    if await db.b2b_clients.find_one({"name_key": d["name"].lower()}):
        raise HTTPException(409, "A client with this name already exists")
    doc = {"id": uid(), "name_key": d["name"].lower(), **d, "created_at": now_iso(), "history": [{"at": now_iso(), "by": admin.get("name"), "event": "client created"}]}
    await db.b2b_clients.insert_one(doc)
    await audit(admin, "b2b_client_created", "b2b_client", doc["id"])
    doc.pop("_id", None)
    return doc


@b2b_router.get("/admin/b2b/clients/{cid}")
async def get_client(cid: str, admin: dict = Depends(admin_only)):
    c = await db.b2b_clients.find_one({"id": cid}, {"_id": 0})
    if not c:
        raise HTTPException(404, "Client not found")
    sites = [await _site_view(s) async for s in db.b2b_sites.find({"client_id": cid}, {"_id": 0}).sort("created_at", 1)]
    return {**c, "sites": sites}


@b2b_router.put("/admin/b2b/clients/{cid}")
async def update_client(cid: str, body: ClientIn, admin: dict = Depends(admin_only)):
    c = await db.b2b_clients.find_one({"id": cid})
    if not c:
        raise HTTPException(404, "Client not found")
    d = _client_doc(body)
    clash = await db.b2b_clients.find_one({"name_key": d["name"].lower(), "id": {"$ne": cid}})
    if clash:
        raise HTTPException(409, "A client with this name already exists")
    ev = f"status {c['status']} to {d['status']}" if c["status"] != d["status"] else "details updated"
    await db.b2b_clients.update_one({"id": cid}, {"$set": {**d, "name_key": d["name"].lower()}, "$push": {"history": {"at": now_iso(), "by": admin.get("name"), "event": ev}}})
    await audit(admin, "b2b_client_updated", "b2b_client", cid, {"status": d["status"]})
    return await get_client(cid, admin)


# ---------------------------------------------------------------- admin: sites and staff
@b2b_router.post("/admin/b2b/clients/{cid}/sites")
async def create_site(cid: str, body: SiteIn, admin: dict = Depends(admin_only)):
    if not await db.b2b_clients.find_one({"id": cid}):
        raise HTTPException(404, "Client not found")
    doc = {"id": uid(), "client_id": cid, **_site_doc(body), "staff": [], "created_at": now_iso()}
    await db.b2b_sites.insert_one(doc)
    await audit(admin, "b2b_site_created", "b2b_site", doc["id"])
    doc.pop("_id", None)
    return await _site_view(doc)


@b2b_router.put("/admin/b2b/sites/{sid}")
async def update_site(sid: str, body: SiteIn, admin: dict = Depends(admin_only)):
    s = await db.b2b_sites.find_one({"id": sid})
    if not s:
        raise HTTPException(404, "Site not found")
    d = _site_doc(body)
    if "lat" not in d:                                    # a new link without coordinates must not keep an old pin
        await db.b2b_sites.update_one({"id": sid}, {"$unset": {"lat": "", "lng": ""}})
    await db.b2b_sites.update_one({"id": sid}, {"$set": d})
    await audit(admin, "b2b_site_updated", "b2b_site", sid)
    return await _site_view(await db.b2b_sites.find_one({"id": sid}, {"_id": 0}))


@b2b_router.get("/admin/b2b/staff")
async def staff_pool(admin: dict = Depends(admin_only)):
    """Active partners who can be put on a site: people, not vendor businesses."""
    q = {"role": "partner", "status": "active", "partner.type": {"$nin": ["vendor"]}, "client_id": {"$exists": False}}      # TezHelp's own staff only
    return [{"id": u["id"], "name": u["name"], "mobile": u["mobile"], "categories": (u.get("partner") or {}).get("categories", [])}
            async for u in db.users.find(q, {"_id": 0, "id": 1, "name": 1, "mobile": 1, "partner.categories": 1}).sort("name", 1)]


@b2b_router.post("/admin/b2b/sites/{sid}/staff")
async def assign_staff(sid: str, body: AssignIn, admin: dict = Depends(admin_only)):
    s = await db.b2b_sites.find_one({"id": sid})
    if not s:
        raise HTTPException(404, "Site not found")
    p = await db.users.find_one({"id": body.partner_id, "role": "partner", "status": "active"}, {"_id": 0, "id": 1, "name": 1, "partner.type": 1})
    if not p or (p.get("partner") or {}).get("type") == "vendor":
        raise HTTPException(400, "Choose an active staff member")
    owner = (await db.users.find_one({"id": body.partner_id}, {"client_id": 1}) or {}).get("client_id")
    if owner and owner != s["client_id"]:
        raise HTTPException(400, "This person works for another office")
    if any(x["partner_id"] == body.partner_id for x in s.get("staff", [])):
        raise HTTPException(409, f"{p['name']} is already on this site")
    await db.b2b_sites.update_one({"id": sid}, {"$push": {"staff": {"partner_id": body.partner_id, "role": body.role, "since": now_iso()}}})
    await audit(admin, "b2b_staff_assigned", "b2b_site", sid, {"partner_id": body.partner_id, "role": body.role})
    await notify(body.partner_id, "account", "New site assigned", f"You are now a {body.role} at {s['name']}. Open My sites for the address and timings.", "/partner", must_see=True)
    return await _site_view(await db.b2b_sites.find_one({"id": sid}, {"_id": 0}))


@b2b_router.delete("/admin/b2b/sites/{sid}/staff/{pid}")
async def unassign_staff(sid: str, pid: str, admin: dict = Depends(admin_only)):
    r = await db.b2b_sites.update_one({"id": sid}, {"$pull": {"staff": {"partner_id": pid}}})
    if not r.matched_count:
        raise HTTPException(404, "Site not found")
    await audit(admin, "b2b_staff_removed", "b2b_site", sid, {"partner_id": pid})
    return await _site_view(await db.b2b_sites.find_one({"id": sid}, {"_id": 0}))


# ---------------------------------------------------------------- admin: enquiry to client
@b2b_router.post("/admin/office-leads/{lid}/convert")
async def convert_lead(lid: str, admin: dict = Depends(admin_only)):
    lead = await db.office_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Enquiry not found")
    if lead.get("client_id") and await db.b2b_clients.find_one({"id": lead["client_id"]}):
        return {"client_id": lead["client_id"], "created": False}
    name = _txt(lead["company"], 100)
    existing = await db.b2b_clients.find_one({"name_key": name.lower()})
    if existing:
        cid, created = existing["id"], False
    else:
        plan = lead.get("plan") if lead.get("plan") in PLANS else "Standard"
        cid = uid()
        await db.b2b_clients.insert_one({"id": cid, "name_key": name.lower(), "name": name, "contact_name": lead.get("contact_name", ""), "mobile": lead.get("mobile", ""),
                                         "email": lead.get("email", ""), "gst_no": "", "billing_address": "", "status": "prospect", "plan": plan, "monthly_fee": 0, "start_date": "",
                                         "notes": f"From website enquiry. Area: {lead.get('area', '')}. Team size: {lead.get('size', '')}.", "source_lead_id": lid,
                                         "created_at": now_iso(), "history": [{"at": now_iso(), "by": admin.get("name"), "event": "created from website enquiry"}]})
        created = True
    await db.office_leads.update_one({"id": lid}, {"$set": {"client_id": cid}})
    await audit(admin, "b2b_lead_converted", "office_lead", lid, {"client_id": cid})
    return {"client_id": cid, "created": created}


# ---------------------------------------------------------------- partner: my sites
@b2b_router.get("/partner/sites")
async def my_sites(user: dict = Depends(partner_only)):
    live = {c["id"]: c async for c in db.b2b_clients.find({"status": {"$in": list(LIVE_STATUS)}}, {"_id": 0, "id": 1, "name": 1})}
    out = []
    async for s in db.b2b_sites.find({"status": "active", "staff.partner_id": user["id"], "client_id": {"$in": list(live)}}, {"_id": 0}).sort("name", 1):
        mine = next(x for x in s["staff"] if x["partner_id"] == user["id"])
        team = await _staff_names({x["partner_id"] for x in s["staff"]})
        out.append({"id": s["id"], "name": s["name"], "client_name": live[s["client_id"]]["name"], "address": s["address"], "city": s.get("city", ""),
                    "map_url": C.map_url(s), "map_precise": C.has_pin(s), "access_instructions": s.get("access_instructions", ""), "on_site": s.get("on_site") or {},
                    "shift": s.get("shift") or {}, "my_role": mine["role"], "area_sqft": s.get("area_sqft", 0), "ac_count": s.get("ac_count", 0), "washrooms": s.get("washrooms", 0),
                    "team": [{"name": (team.get(x["partner_id"]) or {}).get("name", ""), "role": x["role"], "mobile": (team.get(x["partner_id"]) or {}).get("mobile", "") if x["role"] == "supervisor" else ""} for x in s["staff"] if x["partner_id"] != user["id"]]})
    return out
