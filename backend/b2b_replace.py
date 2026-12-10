"""Late staff, replacements, the office overview, and who fixes a problem.

When a shift is 15 minutes late with nobody checked in, the office is told and offered a same-day replacement from TezHelp at the day-rate
the team set for that role, ready within an hour. One tap on "Send a replacement" asks the TezHelp team, who assign someone. The price goes on
that month's invoice. An office can also fix problems itself, or ask TezHelp to.
"""
from datetime import datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    from backend.b2b_attendance import add_cover, board, CoverIn, ist_now
    from backend.b2b_portal import client_only, _my_staff
    from backend.b2b_tickets import ACTIVE, _event, _view as _ticket_view, _clean
    from backend.b2b_zones import visits as _visits
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    from b2b_attendance import add_cover, board, CoverIn, ist_now
    from b2b_portal import client_only, _my_staff
    from b2b_tickets import ACTIVE, _event, _view as _ticket_view, _clean
    from b2b_zones import visits as _visits

replace_router = APIRouter(prefix="/api")
TAT_MIN = 60
ALERT = "b2b_alert"


async def _rates() -> dict:
    cfg = await db.settings.find_one({"id": "global"}, {"_id": 0, "replacement_rates": 1}) or {}
    r = cfg.get("replacement_rates") or {}
    return {"cleaner": float(r.get("cleaner") or 0), "technician": float(r.get("technician") or 0)}


async def _office_users(cid: str) -> list:
    return [u["id"] async for u in db.users.find({"role": "client", "client_id": cid, "status": "active"}, {"id": 1})]


async def _admins() -> list:
    return [u["id"] async for u in db.users.find({"role": "admin", "status": "active"}, {"id": 1})]


# ---------------------------------------------------------------- the late alert (called by the alerts job)
async def alert_office_late(r: dict, partner_name: str, site_name: str) -> Optional[dict]:
    """Tell the office a shift has no one checked in, and offer a replacement if a day-rate is set. Called once per shift."""
    if await db.b2b_replacements.find_one({"attendance_id": r["id"]}):
        return None
    kind = (await db.users.find_one({"id": r["partner_id"]}, {"partner.kind": 1}) or {}).get("partner", {}).get("kind", "cleaner")
    role = "technician" if kind == "technician" else "cleaner"
    price = (await _rates())[role]
    users = await _office_users(r["client_id"])
    if not users:
        return None
    offer = {"id": uid(), "attendance_id": r["id"], "client_id": r["client_id"], "site_id": r["site_id"], "site_name": site_name, "missing_partner_id": r["partner_id"],
             "missing_name": partner_name, "role": role, "date": r["date"], "start": r["start"], "end": r["end"], "price": price, "status": "offered" if price > 0 else "no_price",
             "tat_minutes": TAT_MIN, "created_at": now_iso()}
    await db.b2b_replacements.insert_one(offer)
    body = f"{partner_name} has not checked in at {site_name} (shift {r['start']}). "
    body += f"Want TezHelp to send a replacement for today at Rs {price:,.0f}? Ready within {TAT_MIN} minutes." if price > 0 else "Call them, or call TezHelp on 99355 56714 for cover."
    for u in users:
        await notify(u, ALERT, f"{partner_name} has not checked in", body, "/office", dedupe=f"b2b_office_late:{r['id']}:{u}", must_see=True)
    offer.pop("_id", None)
    return offer


# ---------------------------------------------------------------- office: replacements
def _rep_public(x: dict) -> dict:
    return {k: x.get(k) for k in ("id", "site_name", "missing_name", "role", "date", "start", "end", "price", "status", "tat_minutes", "created_at", "requested_at", "deadline", "assigned_name", "assigned_mobile")}


@replace_router.get("/office/replacements")
async def my_replacements(me: dict = Depends(client_only)):
    rows = await db.b2b_replacements.find({"client_id": me["client_id"], "date": today_ist().isoformat()}, {"_id": 0}).sort("created_at", -1).to_list(50)
    return [_rep_public(x) for x in rows]


@replace_router.post("/office/replacements/{rid}/accept")
async def accept(rid: str, me: dict = Depends(client_only)):
    x = await db.b2b_replacements.find_one({"id": rid, "client_id": me["client_id"]})
    if not x:
        raise HTTPException(404, "Offer not found")
    if x["status"] != "offered":
        raise HTTPException(409, "This offer is no longer open")
    now = ist_now()
    await db.b2b_replacements.update_one({"id": rid, "status": "offered"}, {"$set": {"status": "requested", "requested_at": now.isoformat(), "requested_by": me["name"], "deadline": (now + timedelta(minutes=TAT_MIN)).isoformat()}})
    for a in await _admins():
        await notify(a, "account", f"Replacement needed: {me['client']['name']}", f"{x['role'].title()} for {x['site_name']} today, {x['start']} to {x['end']}. Rs {x['price']:,.0f}. Must arrive within {TAT_MIN} minutes.", "/admin", must_see=True)
    await audit(me, "office_replacement_requested", "b2b_replacement", rid)
    return _rep_public(await db.b2b_replacements.find_one({"id": rid}, {"_id": 0}))


@replace_router.post("/office/replacements/{rid}/decline")
async def decline(rid: str, me: dict = Depends(client_only)):
    r = await db.b2b_replacements.update_one({"id": rid, "client_id": me["client_id"], "status": "offered"}, {"$set": {"status": "declined"}})
    if not r.matched_count:
        raise HTTPException(409, "This offer is no longer open")
    return {"ok": True}


# ---------------------------------------------------------------- admin: rates and assigning
class RatesIn(BaseModel):
    cleaner: float = Field(ge=0, le=100000)
    technician: float = Field(ge=0, le=100000)


@replace_router.get("/admin/b2b/replacement-rates")
async def get_rates(admin: dict = Depends(admin_only)):
    return await _rates()


@replace_router.put("/admin/b2b/replacement-rates")
async def set_rates(body: RatesIn, admin: dict = Depends(admin_only)):
    await db.settings.update_one({"id": "global"}, {"$set": {"replacement_rates": {"cleaner": body.cleaner, "technician": body.technician}}}, upsert=True)
    await audit(admin, "b2b_replacement_rates", "settings", "global", body.model_dump())
    return await _rates()


@replace_router.get("/admin/b2b/replacements")
async def admin_replacements(admin: dict = Depends(admin_only)):
    rows = await db.b2b_replacements.find({"status": {"$in": ["requested", "assigned"]}, "date": {"$gte": (today_ist() - timedelta(days=2)).isoformat()}}, {"_id": 0}).sort("requested_at", -1).to_list(50)
    names = {c["id"]: c["name"] async for c in db.b2b_clients.find({"id": {"$in": [r["client_id"] for r in rows]}}, {"_id": 0, "id": 1, "name": 1})}
    return [{**_rep_public(r), "client_name": names.get(r["client_id"], ""), "site_id": r["site_id"]} for r in rows]


class AssignRepIn(BaseModel):
    partner_id: str


@replace_router.post("/admin/b2b/replacements/{rid}/assign")
async def assign_replacement(rid: str, body: AssignRepIn, admin: dict = Depends(admin_only)):
    x = await db.b2b_replacements.find_one({"id": rid})
    if not x or x["status"] != "requested":
        raise HTTPException(409, "This request is not waiting for someone")
    p = await db.users.find_one({"id": body.partner_id}, {"_id": 0, "name": 1, "mobile": 1, "client_id": 1})
    if p and p.get("client_id"):
        raise HTTPException(400, "Pick one of TezHelp's own staff")
    await add_cover(CoverIn(site_id=x["site_id"], date=x["date"], partner_id=body.partner_id, covering=x["missing_name"]), admin)
    await db.b2b_replacements.update_one({"id": rid}, {"$set": {"status": "assigned", "assigned_to": body.partner_id, "assigned_name": p["name"], "assigned_mobile": p["mobile"], "assigned_at": now_iso()}})
    for u in await _office_users(x["client_id"]):
        await notify(u, ALERT, "Replacement is on the way", f"{p['name']} ({p['mobile']}) will cover at {x['site_name']} today.", "/office", must_see=True)
    return {"ok": True}


# ---------------------------------------------------------------- office: problems
class FixIn(BaseModel):
    note: str = Field(min_length=3, max_length=300)


class AssignIn(BaseModel):
    partner_id: str


async def _mine(tid: str, me: dict) -> dict:
    t = await db.b2b_tickets.find_one({"id": tid, "client_id": me["client_id"]})
    if not t:
        raise HTTPException(404, "Ticket not found")
    return t


async def _fresh(tid: str) -> dict:
    v = (await _ticket_view([await db.b2b_tickets.find_one({"id": tid}, {"_id": 0})]))[0]
    for k in ("cost", "billable", "raised_by"):
        v.pop(k, None)
    return v


@replace_router.post("/office/tickets/{tid}/fix")
async def fixed_by_us(tid: str, body: FixIn, me: dict = Depends(client_only)):
    t = await _mine(tid, me)
    if t.get("handler") != "office" or t["status"] in ("closed", "cancelled"):
        raise HTTPException(409, "Only a problem you are handling yourself can be closed here")
    await db.b2b_tickets.update_one({"id": tid}, {"$set": {"status": "closed", "resolution": _clean(body.note, 300), "closed_at": ist_now().isoformat(), "resolved_at": ist_now().isoformat()},
                                                  "$push": {"history": _event(me["name"], f"fixed by the office: {_clean(body.note, 300)}")}})
    return await _fresh(tid)


@replace_router.post("/office/tickets/{tid}/close")
async def close_ticket(tid: str, me: dict = Depends(client_only)):
    t = await _mine(tid, me)
    if t.get("handler") != "office" or t["status"] != "resolved":
        raise HTTPException(409, "Only a problem your staff marked fixed can be closed")
    await db.b2b_tickets.update_one({"id": tid}, {"$set": {"status": "closed", "closed_at": ist_now().isoformat()}, "$push": {"history": _event(me["name"], "closed by the office")}})
    return await _fresh(tid)


@replace_router.post("/office/tickets/{tid}/assign")
async def give_to_staff(tid: str, body: AssignIn, me: dict = Depends(client_only)):
    t = await _mine(tid, me)
    if t.get("handler") != "office" or t["status"] not in ("open", "assigned"):
        raise HTTPException(409, "This problem cannot be given to your staff now")
    p = await _my_staff(body.partner_id, me)
    if p["status"] != "active":
        raise HTTPException(400, "That person is switched off")
    await db.b2b_tickets.update_one({"id": tid}, {"$set": {"assigned_to": p["id"], "status": "assigned"}, "$push": {"history": _event(me["name"], f"given to {p['name']}")}})
    await notify(p["id"], "account", "New repair job", f"{t['ticket_no']}: {t['title']}", "/partner", must_see=True)
    return await _fresh(tid)


@replace_router.post("/office/tickets/{tid}/ask-tezhelp")
async def ask_tezhelp(tid: str, me: dict = Depends(client_only)):
    t = await _mine(tid, me)
    if t.get("handler") != "office" or t["status"] in ("closed", "cancelled"):
        raise HTTPException(409, "TezHelp already has this one, or it is closed")
    await db.b2b_tickets.update_one({"id": tid}, {"$set": {"handler": "tezhelp", "assigned_to": None, "status": "open", "created_at": ist_now().isoformat()}, "$push": {"history": _event(me["name"], "asked TezHelp to fix this")}})
    for a in await _admins():
        await notify(a, "account", f"Help requested: {t['ticket_no']}", f"{t['title']} ({me['client']['name']}). The office wants TezHelp to fix it.", "/admin", must_see=True)
    return await _fresh(tid)


# ---------------------------------------------------------------- office: the overview
@replace_router.get("/office/pulse")
async def pulse(me: dict = Depends(client_only)):
    cid = me["client_id"]
    att = await board(date=None, client_id=cid, admin=me)
    vis = await _visits(None, me)
    try:
        from backend.b2b_portal import checklists as _lists
    except ModuleNotFoundError:
        from b2b_portal import checklists as _lists
    cl = await _lists(None, me)
    rows = await db.b2b_tickets.find({"client_id": cid, "status": {"$in": list(ACTIVE) + ["resolved"]}}, {"_id": 0}).sort("created_at", -1).to_list(30)
    probs = await _ticket_view(rows)
    for v in probs:
        for k in ("cost", "billable", "raised_by"):
            v.pop(k, None)
    missing = [{"partner_name": r["partner_name"], "site_name": r["site_name"], "start": r["start"], "partner_mobile": r.get("partner_mobile", ""), "state": r["state"]} for r in att["rows"] if r["state"] in ("late_not_in", "no_show")]
    reps = [_rep_public(x) async for x in db.b2b_replacements.find({"client_id": cid, "date": today_ist().isoformat()}, {"_id": 0}).sort("created_at", -1)]
    alerts = [a async for a in db.notifications.find({"user_id": me["id"], "type": ALERT}, {"_id": 0, "id": 1, "title": 1, "body": 1, "read": 1, "created_at": 1}).sort("created_at", -1).limit(8)]
    return {"date": att["date"], "attendance": att["counts"], "missing": missing, "checklists": {"done": cl["done"], "total": cl["total"], "pct": cl["pct"]},
            "visits": {"washroom": vis["washroom"], "supply": vis["supply"], "in_progress": vis["in_progress"]},
            "problems": probs, "problem_counts": {"open": sum(1 for v in probs if v["status"] in ACTIVE), "to_close": sum(1 for v in probs if v["status"] == "resolved"), "urgent": sum(1 for v in probs if v["priority"] == "urgent" and v["status"] in ACTIVE)},
            "replacements": reps, "alerts": alerts, "unread_alerts": sum(1 for a in alerts if not a["read"])}


@replace_router.post("/office/alerts/read")
async def read_alerts(me: dict = Depends(client_only)):
    await db.notifications.update_many({"user_id": me["id"], "type": ALERT, "read": False}, {"$set": {"read": True}})
    return {"ok": True}
