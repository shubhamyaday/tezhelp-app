"""Repair and service tickets for office sites.

A ticket can be raised by the office team (a client asked on WhatsApp or a call) or by staff standing in the site. The office assigns a
technician, the technician starts and resolves it with an after photo, and the office closes it. Every ticket carries a 4 hour response
clock: an unassigned ticket older than that shows as overdue. Cost and whether it is billable are set by the office and never shown to staff.
"""
from datetime import datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only
    from backend.uploads import store_image
    from backend.b2b import LIVE_STATUS
    from backend.b2b_attendance import ist_now
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only
    from uploads import store_image
    from b2b import LIVE_STATUS
    from b2b_attendance import ist_now

tickets_router = APIRouter(prefix="/api")

CATEGORIES = ("plumbing", "electrical", "carpentry", "ac", "cleaning", "pest", "other")
PRIORITIES = ("normal", "urgent")
ACTIVE = ("open", "assigned", "in_progress")
SLA_HOURS = 4


def _clean(v: str, n: int) -> str:
    return " ".join((v or "").split())[:n]


class TicketIn(BaseModel):
    client_id: str
    site_id: str
    title: str = Field(min_length=3, max_length=100)
    description: str = Field(default="", max_length=500)
    category: Literal["plumbing", "electrical", "carpentry", "ac", "cleaning", "pest", "other"] = "other"
    priority: Literal["normal", "urgent"] = "normal"
    reported_by: str = Field(default="", max_length=60)        # who at the client asked
    assign_to: Optional[str] = None


class TicketPatch(BaseModel):
    status: Optional[Literal["open", "assigned", "in_progress", "resolved", "closed", "cancelled"]] = None
    assign_to: Optional[str] = None
    priority: Optional[Literal["normal", "urgent"]] = None
    note: str = Field(default="", max_length=300)
    cost: Optional[float] = Field(default=None, ge=0, le=1_000_000)       # before GST
    billable: Optional[bool] = None


async def _next_no() -> str:
    c = await db.counters.find_one_and_update({"id": "b2b_ticket"}, {"$inc": {"n": 1}}, upsert=True, return_document=True)
    return f"TK-{c['n']:04d}"


async def _admins() -> list:
    return [a["id"] async for a in db.users.find({"role": "admin", "status": "active"}, {"id": 1}).limit(20)]


async def _technician(pid: str) -> dict:
    p = await db.users.find_one({"id": pid, "role": "partner", "status": "active"}, {"_id": 0, "id": 1, "name": 1, "partner.type": 1})
    if not p or (p.get("partner") or {}).get("type") == "vendor":
        raise HTTPException(400, "Choose an active staff member")
    return p


async def _view(rows: list, partner: bool = False) -> list:
    now = ist_now()
    ids = {r.get("assigned_to") for r in rows if r.get("assigned_to")} | {r["raised_by"]["id"] for r in rows if r["raised_by"].get("id")}
    users = {u["id"]: u async for u in db.users.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "name": 1, "mobile": 1})}
    sites = {s["id"]: s async for s in db.b2b_sites.find({"id": {"$in": list({r["site_id"] for r in rows})}}, {"_id": 0, "id": 1, "name": 1, "address": 1, "city": 1, "map_link": 1, "lat": 1, "lng": 1, "access_instructions": 1, "on_site": 1})}
    clients = {c["id"]: c["name"] async for c in db.b2b_clients.find({"id": {"$in": list({r["client_id"] for r in rows})}}, {"_id": 0, "id": 1, "name": 1})}
    out = []
    for r in rows:
        age_h = (now - datetime.fromisoformat(r["created_at"])).total_seconds() / 3600
        v = {k: x for k, x in r.items() if k not in ("history",) or not partner}
        v.update({"site_name": (sites.get(r["site_id"]) or {}).get("name", ""), "client_name": clients.get(r["client_id"], ""),
                  "assigned_name": (users.get(r.get("assigned_to")) or {}).get("name", ""), "assigned_mobile": (users.get(r.get("assigned_to")) or {}).get("mobile", ""),
                  "raised_by_name": r["raised_by"].get("name") or (users.get(r["raised_by"].get("id")) or {}).get("name", ""),
                  "overdue": r["status"] == "open" and age_h > SLA_HOURS and r.get("handler", "tezhelp") == "tezhelp", "handler": r.get("handler", "tezhelp"), "age_hours": round(age_h, 1)})
        if partner:
            for k in ("cost", "billable"):
                v.pop(k, None)
            s = sites.get(r["site_id"]) or {}
            v["site"] = {"address": s.get("address", ""), "city": s.get("city", ""), "access_instructions": s.get("access_instructions", ""), "on_site": s.get("on_site") or {}}
        out.append(v)
    return out


def _event(by: str, text: str) -> dict:
    return {"at": now_iso(), "by": by, "event": text}


async def _create(body: TicketIn, raised_by: dict, photo_url: str = "", handler: str = "tezhelp") -> dict:
    site = await db.b2b_sites.find_one({"id": body.site_id, "client_id": body.client_id}, {"_id": 0, "id": 1})
    if not site:
        raise HTTPException(404, "Site not found for this client")
    doc = {"id": uid(), "ticket_no": await _next_no(), "client_id": body.client_id, "site_id": body.site_id, "title": _clean(body.title, 100), "description": _clean(body.description, 500),
           "category": body.category, "priority": body.priority, "reported_by": _clean(body.reported_by, 60), "status": "open", "assigned_to": None, "raised_by": raised_by, "handler": handler,
           "photos": [{"kind": "before", "url": photo_url, "by": raised_by["name"], "at": now_iso()}] if photo_url else [], "cost": 0, "billable": False, "resolution": "",
           "created_at": ist_now().isoformat(), "history": [_event(raised_by["name"], "ticket raised")]}
    await db.b2b_tickets.insert_one(doc)
    return doc


# ---------------------------------------------------------------- admin
@tickets_router.get("/admin/b2b/tickets")
async def list_tickets(group: str = "active", client_id: Optional[str] = None, admin: dict = Depends(admin_only)):
    q: dict = {"client_id": client_id} if client_id else {"handler": {"$ne": "office"}}
    counts = {"active": 0, "overdue": 0, "done": 0}
    async for t in db.b2b_tickets.find(q, {"status": 1, "created_at": 1}):
        if t["status"] in ACTIVE:
            counts["active"] += 1
            if t["status"] == "open" and (ist_now() - datetime.fromisoformat(t["created_at"])).total_seconds() > SLA_HOURS * 3600:
                counts["overdue"] += 1
        else:
            counts["done"] += 1
    if group == "active":
        q["status"] = {"$in": list(ACTIVE)}
    elif group == "done":
        q["status"] = {"$nin": list(ACTIVE)}
    rows = await db.b2b_tickets.find(q, {"_id": 0}).sort("created_at", -1).to_list(500)
    rows.sort(key=lambda r: (r["priority"] != "urgent", r["status"] != "open"))
    return {"counts": counts, "tickets": await _view(rows)}


@tickets_router.post("/admin/b2b/tickets")
async def create_ticket(body: TicketIn, admin: dict = Depends(admin_only)):
    doc = await _create(body, {"kind": "admin", "id": admin["id"], "name": admin.get("name") or "Office"})
    if body.assign_to:
        p = await _technician(body.assign_to)
        await db.b2b_tickets.update_one({"id": doc["id"]}, {"$set": {"assigned_to": p["id"], "status": "assigned"}, "$push": {"history": _event(admin.get("name"), f"assigned to {p['name']}")}})
        await notify(p["id"], "account", "New repair job", f"{doc['ticket_no']}: {doc['title']}", "/partner", must_see=True)
    await audit(admin, "b2b_ticket_created", "b2b_ticket", doc["id"])
    return (await _view([await db.b2b_tickets.find_one({"id": doc["id"]}, {"_id": 0})]))[0]


@tickets_router.get("/admin/b2b/tickets/{tid}")
async def get_ticket(tid: str, admin: dict = Depends(admin_only)):
    t = await db.b2b_tickets.find_one({"id": tid}, {"_id": 0})
    if not t:
        raise HTTPException(404, "Ticket not found")
    return (await _view([t]))[0]


@tickets_router.patch("/admin/b2b/tickets/{tid}")
async def update_ticket(tid: str, body: TicketPatch, admin: dict = Depends(admin_only)):
    t = await db.b2b_tickets.find_one({"id": tid})
    if not t:
        raise HTTPException(404, "Ticket not found")
    by, note = admin.get("name") or "Office", _clean(body.note, 300)
    sets: dict = {}
    events: list = []
    status = body.status or t["status"]
    if body.assign_to:
        p = await _technician(body.assign_to)
        if t["status"] in ("resolved", "closed", "cancelled"):
            raise HTTPException(409, "Reopen the ticket before assigning it")
        sets["assigned_to"] = p["id"]
        events.append(_event(by, f"assigned to {p['name']}"))
        if t["status"] == "open":
            status = "assigned"
        await notify(p["id"], "account", "New repair job", f"{t['ticket_no']}: {t['title']}", "/partner", must_see=True)
    if body.status and body.status != t["status"]:
        if body.status == "assigned" and not (sets.get("assigned_to") or t.get("assigned_to")):
            raise HTTPException(400, "Choose who should do the job first")
        if body.status in ("resolved", "cancelled") and not note:
            raise HTTPException(400, "Add a short note about what was done" if body.status == "resolved" else "Add a short reason for cancelling")
        if body.status in ("open", "assigned", "in_progress") and t["status"] in ("resolved", "closed", "cancelled") and not note:
            raise HTTPException(400, "Add a short reason for reopening")
        if body.status == "closed" and t["status"] != "resolved":
            raise HTTPException(409, "Only a resolved ticket can be closed")
        if body.status == "open":
            sets["assigned_to"] = None
        events.append(_event(by, f"status {t['status']} to {body.status}" + (f": {note}" if note else "")))
        if body.status == "resolved":
            sets.update({"resolution": note, "resolved_at": ist_now().isoformat()})
        if body.status == "closed":
            sets["closed_at"] = ist_now().isoformat()
    elif note:
        events.append(_event(by, f"note: {note}"))
    if body.priority and body.priority != t["priority"]:
        sets["priority"] = body.priority
        events.append(_event(by, f"priority {body.priority}"))
    if body.cost is not None:
        sets["cost"] = round(body.cost, 2)
        events.append(_event(by, f"cost set to {sets['cost']} before GST"))
    if body.billable is not None:
        sets["billable"] = body.billable
    sets["status"] = status
    if not events and sets == {"status": t["status"]} and body.billable is None:
        raise HTTPException(400, "Nothing to change")
    upd: dict = {"$set": sets}
    if events:
        upd["$push"] = {"history": {"$each": events}}
    await db.b2b_tickets.update_one({"id": tid}, upd)
    await audit(admin, "b2b_ticket_updated", "b2b_ticket", tid, {"status": status})
    return (await _view([await db.b2b_tickets.find_one({"id": tid}, {"_id": 0})]))[0]


# ---------------------------------------------------------------- partner
async def _my_site(site_id: str, user: dict) -> dict:
    live = [c["id"] async for c in db.b2b_clients.find({"status": {"$in": list(LIVE_STATUS)}}, {"id": 1})]
    s = await db.b2b_sites.find_one({"id": site_id, "status": "active", "staff.partner_id": user["id"], "client_id": {"$in": live}}, {"_id": 0, "id": 1, "client_id": 1})
    if not s:
        raise HTTPException(403, "You are not assigned to this site")
    return s


@tickets_router.get("/partner/tickets")
async def my_tickets(user: dict = Depends(partner_only)):
    since = (ist_now() - timedelta(days=3)).isoformat()
    q = {"$or": [{"assigned_to": user["id"], "$or": [{"status": {"$in": list(ACTIVE)}}, {"status": "resolved", "resolved_at": {"$gte": since}}]},
                 {"raised_by.id": user["id"], "status": {"$in": list(ACTIVE)}}]}
    rows = await db.b2b_tickets.find(q, {"_id": 0}).sort("created_at", -1).to_list(50)
    return await _view(rows, partner=True)


@tickets_router.post("/partner/tickets")
async def raise_ticket(site_id: str = Form(...), title: str = Form(...), description: str = Form(""), category: str = Form("other"), priority: str = Form("normal"),
                       file: Optional[UploadFile] = File(None), user: dict = Depends(partner_only)):
    s = await _my_site(site_id, user)
    try:
        body = TicketIn(client_id=s["client_id"], site_id=site_id, title=title, description=description, category=category, priority=priority)
    except Exception:
        raise HTTPException(400, "Please add a short title and choose a valid type")
    photo = await store_image(file, user, "photo") if file is not None and file.filename else None
    mine = bool(user.get("client_id"))                      # staff an office added report to that office, which decides who fixes it
    doc = await _create(body, {"kind": "partner", "id": user["id"], "name": user["name"]}, photo["url"] if photo else "", handler="office" if mine else "tezhelp")
    if mine:
        async for o in db.users.find({"role": "client", "client_id": user["client_id"], "status": "active"}, {"id": 1}):
            await notify(o["id"], "b2b_alert", f"Problem reported: {doc['title']}", f"{user['name']} reported it at {s.get('name', 'your site')}. Fix it yourself or ask TezHelp.", "/office", must_see=True)
    else:
        for aid in await _admins():
            await notify(aid, "account", f"Problem reported: {doc['ticket_no']}", f"{doc['title']} (by {user['name']})", "/admin", must_see=True)
    return (await _view([await db.b2b_tickets.find_one({"id": doc["id"]}, {"_id": 0})], partner=True))[0]


async def _assigned(tid: str, user: dict) -> dict:
    t = await db.b2b_tickets.find_one({"id": tid, "assigned_to": user["id"]})
    if not t:
        raise HTTPException(404, "Job not found")
    return t


@tickets_router.post("/partner/tickets/{tid}/start")
async def start(tid: str, user: dict = Depends(partner_only)):
    t = await _assigned(tid, user)
    if t["status"] != "assigned":
        raise HTTPException(409, "This job is already started or closed")
    await db.b2b_tickets.update_one({"id": tid, "status": "assigned"}, {"$set": {"status": "in_progress", "started_at": ist_now().isoformat()}, "$push": {"history": _event(user["name"], "started work")}})
    return (await _view([await db.b2b_tickets.find_one({"id": tid}, {"_id": 0})], partner=True))[0]


@tickets_router.post("/partner/tickets/{tid}/resolve")
async def resolve(tid: str, note: str = Form(...), file: UploadFile = File(...), user: dict = Depends(partner_only)):
    t = await _assigned(tid, user)
    if t["status"] not in ("assigned", "in_progress"):
        raise HTTPException(409, "This job is already finished or closed")
    note = _clean(note, 300)
    if len(note) < 3:
        raise HTTPException(400, "Write a short note about what you did")
    photo = await store_image(file, user, "photo")
    await db.b2b_tickets.update_one({"id": tid, "status": {"$in": ["assigned", "in_progress"]}},
                                    {"$set": {"status": "resolved", "resolution": note, "resolved_at": ist_now().isoformat()},
                                     "$push": {"photos": {"kind": "after", "url": photo["url"], "by": user["name"], "at": now_iso()}, "history": _event(user["name"], f"resolved: {note}")}})
    if t.get("handler") == "office":
        async for o in db.users.find({"role": "client", "client_id": t["client_id"], "status": "active"}, {"id": 1}):
            await notify(o["id"], "b2b_alert", f"Fixed: {t['title']}", f"{user['name']} says it is fixed. Please check and close it.", "/office", must_see=True)
    else:
        for aid in await _admins():
            await notify(aid, "account", f"Fixed: {t['ticket_no']}", f"{t['title']} resolved by {user['name']}. Please review and close.", "/admin", must_see=True)
    return (await _view([await db.b2b_tickets.find_one({"id": tid}, {"_id": 0})], partner=True))[0]
