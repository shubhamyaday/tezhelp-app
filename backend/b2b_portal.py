"""Office self-service: an office creates its own account, adds its sites and its own cleaners and technicians, and follows attendance,
checklists, repairs and invoices. Everything here is scoped to the signed-in office's own client record; costs and fees are never shown.
A new office is live at once (status "trial"): the team is told, and sets the plan and monthly fee later."""
import re
from datetime import timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field, field_validator

try:
    from backend.core import *  # noqa
    from backend.auth_routes import normalize_email, session_response
    from backend.b2b import GSTIN, SiteIn, _site_doc, _site_view, _txt
    from backend.b2b_attendance import board, ensure_day, ist_now
    from backend.b2b_billing import _public as _inv_public, pdf as _inv_pdf
    from backend.b2b_checklist import DEFAULT_TEMPLATE, Item, _clean as _clean_items, _counts, _names, ensure_run
    from backend.b2b_tickets import ACTIVE, TicketIn, _create as _create_ticket, _event, _view as _ticket_view
    from backend.partners import admin_only
    from backend.uploads import store_image
except ModuleNotFoundError:
    from core import *  # noqa
    from auth_routes import normalize_email, session_response
    from b2b import GSTIN, SiteIn, _site_doc, _site_view, _txt
    from b2b_attendance import board, ensure_day, ist_now
    from b2b_billing import _public as _inv_public, pdf as _inv_pdf
    from b2b_checklist import DEFAULT_TEMPLATE, Item, _clean as _clean_items, _counts, _names, ensure_run
    from b2b_tickets import ACTIVE, TicketIn, _create as _create_ticket, _event, _view as _ticket_view
    from partners import admin_only
    from uploads import store_image

portal_router = APIRouter(prefix="/api")

MAX_SITES = 20
MAX_STAFF = 100
STAFF_KINDS = ("cleaner", "technician")


# ---------------------------------------------------------------- access
async def client_only(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "client" or not user.get("client_id"):
        raise HTTPException(403, "Offices only")
    c = await db.b2b_clients.find_one({"id": user["client_id"]}, {"_id": 0})
    if not c:
        raise HTTPException(403, "Office account not found")
    return {**user, "client": c}


async def _my_site(sid: str, me: dict) -> dict:
    s = await db.b2b_sites.find_one({"id": sid, "client_id": me["client_id"]}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Site not found")
    return s


async def _my_staff(pid: str, me: dict) -> dict:
    u = await db.users.find_one({"id": pid, "role": "partner", "client_id": me["client_id"]})
    if not u:
        raise HTTPException(404, "Staff member not found")
    return u


async def _admins() -> list:
    return [a["id"] async for a in db.users.find({"role": "admin", "status": "active"}, {"id": 1}).limit(20)]


# ---------------------------------------------------------------- sign up
class SignupIn(BaseModel):
    company: str = Field(min_length=2, max_length=100)
    contact_name: str = Field(min_length=2, max_length=60)
    mobile: str
    pin: str
    email: str = Field(default="", max_length=80)
    gst_no: str = Field(default="", max_length=20)
    address: str = Field(default="", max_length=300)

    @field_validator("gst_no")
    @classmethod
    def _gst(cls, v: str) -> str:
        v = (v or "").strip().upper()
        if v and not GSTIN.match(v):
            raise ValueError("That GST number does not look right. Leave it empty to add it later.")
        return v


@portal_router.post("/office/signup")
async def signup(body: SignupIn, request: Request):
    rate_limit(request, "office_signup", 8, 3600)
    validate_pin(body.pin)
    mobile = normalize_mobile(body.mobile)
    email = normalize_email(body.email)
    if await db.blacklist.find_one({"mobile": mobile}):
        raise HTTPException(403, "This number cannot be used. Please call us.")
    if await db.users.find_one({"mobile": mobile}) or (email and await db.users.find_one({"email": email})):
        raise HTTPException(409, "ACCOUNT_EXISTS")
    name = _txt(body.company, 100)
    if await db.b2b_clients.find_one({"name_key": name.lower()}):
        raise HTTPException(409, "An office with this name is already on TezHelp. Ask them to add you, or call us.")
    cid, user_id = uid(), uid()
    free_seq = (await db.counters.find_one_and_update({"id": "free_office"}, {"$inc": {"n": 1}}, upsert=True, return_document=True))["n"]
    client = {"id": cid, "name_key": name.lower(), "name": name, "contact_name": _txt(body.contact_name, 60), "mobile": mobile, "email": email or "",
              "gst_no": body.gst_no, "billing_address": _txt(body.address, 300), "status": "trial", "plan": "Free", "free_seq": free_seq, "monthly_fee": 0,
              "start_date": today_ist().isoformat(), "notes": "Signed up on the app on the free plan.", "self_signup": True, "owner_id": user_id,
              "created_at": now_iso(), "history": [{"at": now_iso(), "by": body.contact_name, "event": "signed up on the app"}]}
    user = {"id": user_id, "name": _txt(body.contact_name, 60), "mobile": mobile, "email": email, "pin_hash": hash_pin(body.pin), "role": "client", "client_id": cid,
            "status": "active", "source": "office_signup", "notif_prefs": {}, "session_version": 0, "created_at": now_iso()}
    await db.b2b_clients.insert_one(client)
    try:
        await db.users.insert_one(user)
    except Exception:
        await db.b2b_clients.delete_one({"id": cid})
        raise HTTPException(409, "ACCOUNT_EXISTS")
    for aid in await _admins():
        await notify(aid, "account", f"New office signed up: {name}", f"{body.contact_name}, {mobile}. Free plan, office number {free_seq}.", "/admin", must_see=True)
    await audit(user, "office_signup", "b2b_client", cid)
    return session_response(user)


# ---------------------------------------------------------------- me and sites
def _client_view(c: dict) -> dict:
    return {k: c.get(k, "") for k in ("id", "name", "contact_name", "mobile", "email", "gst_no", "billing_address", "status", "plan", "free_seq")}


@portal_router.get("/office/me")
async def office_me(me: dict = Depends(client_only)):
    sites = [await _site_view(s) async for s in db.b2b_sites.find({"client_id": me["client_id"]}, {"_id": 0}).sort("created_at", 1)]
    staff = [_staff_card(u, sites) async for u in db.users.find({"role": "partner", "client_id": me["client_id"]}, {"_id": 0, "pin_hash": 0}).sort("name", 1)]
    return {"client": _client_view(me["client"]), "sites": sites, "staff": staff}


@portal_router.post("/office/sites")
async def add_site(body: SiteIn, me: dict = Depends(client_only)):
    if await db.b2b_sites.count_documents({"client_id": me["client_id"]}) >= MAX_SITES:
        raise HTTPException(409, "You have reached the site limit. Please call us to add more.")
    doc = {"id": uid(), "client_id": me["client_id"], **_site_doc(body), "staff": [], "checklist": _clean_items([Item(**t) for t in DEFAULT_TEMPLATE]), "created_at": now_iso()}
    await db.b2b_sites.insert_one(doc)
    await audit(me, "office_site_created", "b2b_site", doc["id"])
    doc.pop("_id", None)
    return await _site_view(doc)


@portal_router.put("/office/sites/{sid}")
async def edit_site(sid: str, body: SiteIn, me: dict = Depends(client_only)):
    await _my_site(sid, me)
    d = _site_doc(body)
    if "lat" not in d:
        await db.b2b_sites.update_one({"id": sid}, {"$unset": {"lat": "", "lng": ""}})
    await db.b2b_sites.update_one({"id": sid}, {"$set": d})
    await audit(me, "office_site_updated", "b2b_site", sid)
    return await _site_view(await db.b2b_sites.find_one({"id": sid}, {"_id": 0}))


# ---------------------------------------------------------------- staff
class OfficeStaffIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mobile: str = Field(min_length=10, max_length=16)
    pin: Optional[str] = Field(default=None, pattern=r"^\d{4}$")
    kind: Literal["cleaner", "technician"] = "cleaner"
    active: bool = True


class AssignIn(BaseModel):
    partner_id: str
    role: Literal["cleaner", "technician"] = "cleaner"


def _staff_card(u: dict, sites: list) -> dict:
    on = [{"site_id": s["id"], "site": s["name"], "role": m["role"]} for s in sites for m in s.get("staff", []) if m["partner_id"] == u["id"]]
    return {"id": u["id"], "name": u["name"], "mobile": u["mobile"], "status": u["status"], "kind": (u.get("partner") or {}).get("kind", "cleaner"), "sites": on}


async def _sites_of(me: dict) -> list:
    return await db.b2b_sites.find({"client_id": me["client_id"]}, {"_id": 0, "id": 1, "name": 1, "staff": 1}).to_list(100)


@portal_router.post("/office/staff")
async def add_staff(body: OfficeStaffIn, me: dict = Depends(client_only)):
    if not body.pin:
        raise HTTPException(400, "Set a 4-digit PIN so they can sign in")
    if await db.users.count_documents({"role": "partner", "client_id": me["client_id"]}) >= MAX_STAFF:
        raise HTTPException(409, "You have reached the staff limit. Please call us.")
    mobile = normalize_mobile(body.mobile)
    if await db.blacklist.find_one({"mobile": mobile}):
        raise HTTPException(403, "This number cannot be used. Please call us.")
    if await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "Someone already uses this mobile number")
    u = {"id": uid(), "name": body.name.strip(), "mobile": mobile, "email": None, "pin_hash": hash_pin(body.pin), "role": "partner", "client_id": me["client_id"],
         "status": "active" if body.active else "inactive", "source": "office", "notif_prefs": {}, "session_version": 0, "created_at": now_iso(),
         "partner": {"type": "human", "engagement": "full_time", "kind": body.kind, "categories": [], "weekly": {}, "leave_dates": [], "areas": [], "online": True, "photo_url": ""}}
    await db.users.insert_one(u)
    await audit(me, "office_staff_added", "user", u["id"])
    return _staff_card(u, [])


@portal_router.put("/office/staff/{pid}")
async def edit_staff(pid: str, body: OfficeStaffIn, me: dict = Depends(client_only)):
    u = await _my_staff(pid, me)
    if u["status"] == "banned":
        raise HTTPException(409, "This person has been suspended. Please call us.")
    mobile = normalize_mobile(body.mobile)
    if mobile != u["mobile"] and await db.users.find_one({"mobile": mobile}):
        raise HTTPException(409, "Someone already uses this mobile number")
    sets = {"name": body.name.strip(), "mobile": mobile, "status": "active" if body.active else "inactive", "partner.kind": body.kind}
    bump = not body.active
    if body.pin:
        sets["pin_hash"] = hash_pin(body.pin)
        bump = True
    await db.users.update_one({"id": pid}, {"$set": sets, **({"$inc": {"session_version": 1}} if bump else {})})
    await audit(me, "office_staff_updated", "user", pid, {"pin_reset": bool(body.pin), "active": body.active})
    return _staff_card(await db.users.find_one({"id": pid}, {"_id": 0, "pin_hash": 0}), await _sites_of(me))


@portal_router.post("/office/sites/{sid}/staff")
async def assign(sid: str, body: AssignIn, me: dict = Depends(client_only)):
    s = await _my_site(sid, me)
    p = await _my_staff(body.partner_id, me)
    if p["status"] != "active":
        raise HTTPException(400, "Switch this person on before putting them on a site")
    if any(x["partner_id"] == p["id"] for x in s.get("staff", [])):
        raise HTTPException(409, f"{p['name']} is already on this site")
    await db.b2b_sites.update_one({"id": sid}, {"$push": {"staff": {"partner_id": p["id"], "role": body.role, "since": now_iso()}}})
    await notify(p["id"], "account", "New site assigned", f"You are now a {body.role} at {s['name']}. Open My sites for the address and timings.", "/partner", must_see=True)
    await audit(me, "office_staff_assigned", "b2b_site", sid, {"partner_id": p["id"]})
    return await _site_view(await db.b2b_sites.find_one({"id": sid}, {"_id": 0}))


@portal_router.delete("/office/sites/{sid}/staff/{pid}")
async def unassign(sid: str, pid: str, me: dict = Depends(client_only)):
    await _my_site(sid, me)
    await db.b2b_sites.update_one({"id": sid}, {"$pull": {"staff": {"partner_id": pid}}})
    await audit(me, "office_staff_removed", "b2b_site", sid, {"partner_id": pid})
    return await _site_view(await db.b2b_sites.find_one({"id": sid}, {"_id": 0}))


# ---------------------------------------------------------------- attendance and checklists
@portal_router.get("/office/attendance")
async def attendance(date: Optional[str] = None, me: dict = Depends(client_only)):
    return await board(date=date, client_id=me["client_id"], admin=me)


@portal_router.get("/office/checklists")
async def checklists(date: Optional[str] = None, me: dict = Depends(client_only)):
    from datetime import date as _date
    d = date or today_ist().isoformat()
    try:
        _date.fromisoformat(d)
    except ValueError:
        raise HTTPException(400, "Date must look like 2026-12-31")
    await ensure_day(d, client_id=me["client_id"])
    site_ids = {r["site_id"] async for r in db.b2b_attendance.find({"date": d, "client_id": me["client_id"], "status": {"$ne": "leave"}}, {"site_id": 1})}
    runs = []
    for sid in site_ids:
        run = await ensure_run(sid, d)
        if run:
            runs.append({**run, **_counts(run), **await _names(run)})
    runs.sort(key=lambda r: r["site_name"])
    total, done = sum(r["total"] for r in runs), sum(r["done"] for r in runs)
    return {"date": d, "runs": runs, "done": done, "total": total, "pct": round(100 * done / total) if total else 0}


class TemplateIn(BaseModel):
    items: list[Item] = Field(max_length=40)


@portal_router.get("/office/sites/{sid}/checklist")
async def get_template(sid: str, me: dict = Depends(client_only)):
    s = await _my_site(sid, me)
    return {"items": s.get("checklist") or DEFAULT_TEMPLATE, "is_default": not s.get("checklist")}


@portal_router.put("/office/sites/{sid}/checklist")
async def save_template(sid: str, body: TemplateIn, me: dict = Depends(client_only)):
    await _my_site(sid, me)
    items = _clean_items(body.items)
    await db.b2b_sites.update_one({"id": sid}, {"$set": {"checklist": items}})
    await audit(me, "office_checklist_saved", "b2b_site", sid, {"items": len(items)})
    return {"items": items}


# ---------------------------------------------------------------- repairs
def _ticket_public(v: dict) -> dict:
    for k in ("cost", "billable", "raised_by"):
        v.pop(k, None)
    return v


@portal_router.get("/office/tickets")
async def tickets(group: str = "active", me: dict = Depends(client_only)):
    q: dict = {"client_id": me["client_id"]}
    q["status"] = {"$in": list(ACTIVE)} if group == "active" else {"$nin": list(ACTIVE)}
    rows = await db.b2b_tickets.find(q, {"_id": 0}).sort("created_at", -1).to_list(200)
    return [_ticket_public(v) for v in await _ticket_view(rows)]


@portal_router.post("/office/tickets")
async def raise_ticket(site_id: str = Form(...), title: str = Form(...), description: str = Form(""), category: str = Form("other"), priority: str = Form("normal"),
                       file: Optional[UploadFile] = File(None), me: dict = Depends(client_only)):
    await _my_site(site_id, me)
    try:
        body = TicketIn(client_id=me["client_id"], site_id=site_id, title=title, description=description, category=category, priority=priority, reported_by=me["name"])
    except Exception:
        raise HTTPException(400, "Please add a short title and choose a valid type")
    photo = await store_image(file, me, "photo") if file is not None and file.filename else None
    doc = await _create_ticket(body, {"kind": "client", "id": me["id"], "name": me["name"]}, photo["url"] if photo else "")
    for aid in await _admins():
        await notify(aid, "account", f"Repair requested: {doc['ticket_no']}", f"{doc['title']} ({me['client']['name']})", "/admin", must_see=True)
    return _ticket_public((await _ticket_view([await db.b2b_tickets.find_one({"id": doc["id"]}, {"_id": 0})]))[0])


@portal_router.post("/office/tickets/{tid}/cancel")
async def cancel_ticket(tid: str, me: dict = Depends(client_only)):
    t = await db.b2b_tickets.find_one({"id": tid, "client_id": me["client_id"]})
    if not t:
        raise HTTPException(404, "Ticket not found")
    if t["status"] != "open":
        raise HTTPException(409, "Only a ticket nobody has picked up yet can be cancelled. Please call us.")
    await db.b2b_tickets.update_one({"id": tid}, {"$set": {"status": "cancelled"}, "$push": {"history": _event(me["name"], "cancelled by the office")}})
    return _ticket_public((await _ticket_view([await db.b2b_tickets.find_one({"id": tid}, {"_id": 0})]))[0])


# ---------------------------------------------------------------- invoices
@portal_router.get("/office/invoices")
async def invoices(me: dict = Depends(client_only)):
    q = {"client_id": me["client_id"], "status": {"$in": ["issued", "paid"]}}
    rows = [_inv_public(i) async for i in db.b2b_invoices.find(q, {"_id": 0}).sort("month", -1).limit(60)]
    return {"invoices": rows, "outstanding": r2(sum(r["balance"] for r in rows)), "overdue": r2(sum(r["balance"] for r in rows if r["overdue"]))}


async def _my_invoice(iid: str, me: dict) -> dict:
    inv = await db.b2b_invoices.find_one({"id": iid, "client_id": me["client_id"], "status": {"$in": ["issued", "paid"]}}, {"_id": 0})
    if not inv:
        raise HTTPException(404, "Invoice not found")
    return inv


@portal_router.get("/office/invoices/{iid}")
async def invoice(iid: str, me: dict = Depends(client_only)):
    return _inv_public(await _my_invoice(iid, me))


@portal_router.get("/office/invoices/{iid}/pdf")
async def invoice_pdf(iid: str, me: dict = Depends(client_only)):
    await _my_invoice(iid, me)
    return await _inv_pdf(iid, admin=me)


# ---------------------------------------------------------------- admin: give an office a login
class ClientLoginIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    mobile: str
    pin: str = Field(pattern=r"^\d{4}$")


async def _owner(cid: str) -> Optional[dict]:
    return await db.users.find_one({"role": "client", "client_id": cid}, {"_id": 0, "pin_hash": 0})


@portal_router.get("/admin/b2b/clients/{cid}/login")
async def client_login_get(cid: str, admin: dict = Depends(admin_only)):
    u = await _owner(cid)
    return {"exists": bool(u), "name": (u or {}).get("name", ""), "mobile": (u or {}).get("mobile", ""), "status": (u or {}).get("status", "")}


@portal_router.put("/admin/b2b/clients/{cid}/login")
async def client_login_set(cid: str, body: ClientLoginIn, admin: dict = Depends(admin_only)):
    """Create the office's login, or change its name, mobile and PIN. The office signs in with mobile + PIN and sees its own dashboard."""
    if not await db.b2b_clients.find_one({"id": cid}):
        raise HTTPException(404, "Client not found")
    mobile = normalize_mobile(body.mobile)
    u = await db.users.find_one({"role": "client", "client_id": cid})
    other = await db.users.find_one({"mobile": mobile})
    if other and (not u or other["id"] != u["id"]):
        raise HTTPException(409, "Someone already uses this mobile number")
    if u:
        await db.users.update_one({"id": u["id"]}, {"$set": {"name": body.name.strip(), "mobile": mobile, "pin_hash": hash_pin(body.pin), "status": "active"}, "$inc": {"session_version": 1}})
        uid_ = u["id"]
    else:
        uid_ = uid()
        await db.users.insert_one({"id": uid_, "name": body.name.strip(), "mobile": mobile, "email": None, "pin_hash": hash_pin(body.pin), "role": "client", "client_id": cid,
                                   "status": "active", "source": "admin", "notif_prefs": {}, "session_version": 0, "created_at": now_iso()})
    await audit(admin, "b2b_client_login_set", "user", uid_, {"created": not u})
    return {"exists": True, "name": body.name.strip(), "mobile": mobile, "status": "active"}
