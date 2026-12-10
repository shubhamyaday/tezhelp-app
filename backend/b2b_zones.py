"""Washroom and supply QR codes, plus the visits staff log with them.

An office puts a washroom QR in each washroom (or block) and a supply QR at the pantry or store. Staff who are checked in at the site scan it:
 - washroom: a selfie and a "before" photo start the clean; an "after" photo ends it. Start and end times are recorded by the server.
 - supply: a "before" photo starts the restock; the items and units put out, and an "after" photo, end it.
The office sees every visit, with the photos and how long it took. Only the office that owns the zone can print or replace its code.
"""
import json
import secrets
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import partner_only
    from backend.uploads import store_image
    from backend.b2b_attendance import ist_now, ensure_day
    from backend.b2b_portal import client_only, _my_site
    from backend.b2b_qr import app_url, _matrix, qr_page, get_qr, rotate_qr, ensure_token, qr_url, CHECKIN_STEPS
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import partner_only
    from uploads import store_image
    from b2b_attendance import ist_now, ensure_day
    from b2b_portal import client_only, _my_site
    from b2b_qr import app_url, _matrix, qr_page, get_qr, rotate_qr, ensure_token, qr_url, CHECKIN_STEPS

zones_router = APIRouter(prefix="/api")

KINDS = ("washroom", "supply")
UNITS = ("pcs", "packs", "rolls", "bottles", "litres", "boxes", "kg", "refills")
DEFAULT_SUPPLIES = [
    {"item": "Toilet tissue", "unit": "rolls"}, {"item": "Handwash", "unit": "bottles"}, {"item": "Hand towels / tissue", "unit": "packs"},
    {"item": "Air freshener", "unit": "pcs"}, {"item": "Garbage bags", "unit": "packs"}, {"item": "Phenyl / floor cleaner", "unit": "litres"},
    {"item": "Urinal cubes", "unit": "pcs"}, {"item": "Tea / coffee", "unit": "packs"}, {"item": "Sugar", "unit": "kg"}, {"item": "Water bottles", "unit": "boxes"},
]
MAX_ZONES = 20
STEPS = {
    "washroom": "1. Scan this code when you start cleaning.\n2. Take a selfie and a BEFORE photo, then clean.\n3. Scan again, take an AFTER photo and tap Finish.",
    "supply": "1. Scan this code when you start restocking.\n2. Take a BEFORE photo and put the supplies out.\n3. Scan again, pick the items and units, take an AFTER photo and tap Finish.",
}


def zone_url(token: str) -> str:
    return f"{app_url()}/z/{token}"


class ZoneIn(BaseModel):
    kind: Literal["washroom", "supply"]
    name: str = Field(min_length=2, max_length=60)


class SupplyIn(BaseModel):
    items: list[dict] = Field(max_length=40)


async def _catalog(client_id: str) -> list:
    c = await db.b2b_clients.find_one({"id": client_id}, {"_id": 0, "supply_items": 1}) or {}
    seen, out = set(), []
    for it in DEFAULT_SUPPLIES + (c.get("supply_items") or []):
        if it["item"].lower() not in seen:
            seen.add(it["item"].lower())
            out.append(it)
    return out


# ---------------------------------------------------------------- staff
async def _resolve(token: str, user: dict) -> tuple:
    z = await db.b2b_zones.find_one({"qr_token": token, "status": "active"}, {"_id": 0}) if token and len(token) <= 40 else None
    if not z:
        raise HTTPException(404, "This QR code is not valid. Ask your supervisor.")
    site = await db.b2b_sites.find_one({"id": z["site_id"], "status": "active"}, {"_id": 0})
    client = await db.b2b_clients.find_one({"id": z["client_id"], "status": {"$in": ["trial", "active"]}}, {"_id": 0, "name": 1})
    if not site or not client:
        raise HTTPException(404, "This QR code is not valid. Ask your supervisor.")
    await ensure_day(today_ist().isoformat(), partner_id=user["id"], client_id=z["client_id"])
    here = await db.b2b_attendance.find_one({"site_id": z["site_id"], "partner_id": user["id"], "date": today_ist().isoformat()}, {"_id": 0, "status": 1})
    return z, site, client, here


def _public_visit(v: dict) -> dict:
    return {k: v.get(k) for k in ("id", "zone_id", "zone_name", "kind", "site_id", "site_name", "partner_id", "partner_name", "date", "started_at", "ended_at", "minutes",
                                  "selfie_url", "before_url", "after_url", "items", "note", "status")}


@zones_router.get("/partner/zone/{token}")
async def zone_scan(token: str, user: dict = Depends(partner_only)):
    z, site, client, here = await _resolve(token, user)
    open_v = await db.b2b_visits.find_one({"zone_id": z["id"], "partner_id": user["id"], "status": "in_progress"}, {"_id": 0})
    msg = ""
    if not here:
        msg = "You are not on the roster for this site today. Ask your supervisor."
    elif here["status"] != "checked_in" and not open_v:
        msg = "Check in at this site first, by scanning the site's check-in code."
    mine = [_public_visit(v) async for v in db.b2b_visits.find({"zone_id": z["id"], "partner_id": user["id"], "date": today_ist().isoformat()}, {"_id": 0}).sort("started_at", -1).limit(10)]
    return {"zone": {"id": z["id"], "name": z["name"], "kind": z["kind"]}, "site_name": site["name"], "client_name": client["name"], "message": msg,
            "open_visit": _public_visit(open_v) if open_v else None, "today": mine, "catalog": await _catalog(z["client_id"]), "units": list(UNITS)}


@zones_router.post("/partner/zone/{token}/start")
async def zone_start(token: str, selfie: Optional[UploadFile] = File(None), before: Optional[UploadFile] = File(None), user: dict = Depends(partner_only)):
    z, site, client, here = await _resolve(token, user)
    if not here or here["status"] != "checked_in":
        raise HTTPException(403, "Check in at this site first, by scanning the site's check-in code.")
    if await db.b2b_visits.find_one({"zone_id": z["id"], "partner_id": user["id"], "status": "in_progress"}):
        raise HTTPException(409, "You already started here. Finish it first.")
    has = lambda f: f is not None and getattr(f, "filename", "")
    if z["kind"] == "washroom" and not has(selfie):
        raise HTTPException(400, "Take a selfie to start")
    if not has(before):
        raise HTTPException(400, "Take a BEFORE photo to start")
    sp = await store_image(selfie, user, "photo") if has(selfie) else None
    bp = await store_image(before, user, "photo")
    now = ist_now()
    v = {"id": uid(), "zone_id": z["id"], "zone_name": z["name"], "kind": z["kind"], "client_id": z["client_id"], "site_id": site["id"], "site_name": site["name"],
         "partner_id": user["id"], "partner_name": user["name"], "date": now.date().isoformat(), "started_at": now.isoformat(), "ended_at": None, "minutes": None,
         "selfie_url": sp["url"] if sp else "", "before_url": bp["url"], "after_url": "", "items": [], "note": "", "status": "in_progress"}
    await db.b2b_visits.insert_one(v)
    return _public_visit(v)


@zones_router.post("/partner/zone/{token}/finish")
async def zone_finish(token: str, after: Optional[UploadFile] = File(None), items: str = Form("[]"), note: str = Form(""), user: dict = Depends(partner_only)):
    z, site, client, here = await _resolve(token, user)
    v = await db.b2b_visits.find_one({"zone_id": z["id"], "partner_id": user["id"], "status": "in_progress"}, {"_id": 0})
    if not v:
        raise HTTPException(409, "Start first by taking the BEFORE photo")
    if after is None or not getattr(after, "filename", ""):
        raise HTTPException(400, "Take an AFTER photo to finish")
    lines = []
    if z["kind"] == "supply":
        try:
            raw = json.loads(items or "[]")
            for it in raw[:30]:
                name, unit, qty = " ".join(str(it.get("item", "")).split())[:60], str(it.get("unit", "")), float(it.get("qty", 0))
                if name and unit in UNITS and 0 < qty <= 10000:
                    lines.append({"item": name, "unit": unit, "qty": qty})
        except Exception:
            raise HTTPException(400, "Items are not valid")
        if not lines:
            raise HTTPException(400, "Pick at least one item you put out, with the unit and quantity")
    ap = await store_image(after, user, "photo")
    now = ist_now()
    mins = max(0, round((now - datetime.fromisoformat(v["started_at"])).total_seconds() / 60))
    sets = {"ended_at": now.isoformat(), "minutes": mins, "after_url": ap["url"], "items": lines, "note": " ".join(note.split())[:200], "status": "done"}
    await db.b2b_visits.update_one({"id": v["id"], "status": "in_progress"}, {"$set": sets})
    return _public_visit({**v, **sets})


# ---------------------------------------------------------------- office
async def _my_zone(zid: str, me: dict) -> dict:
    z = await db.b2b_zones.find_one({"id": zid, "client_id": me["client_id"], "status": "active"}, {"_id": 0})
    if not z:
        raise HTTPException(404, "QR code not found")
    return z


@zones_router.get("/office/sites/{sid}/zones")
async def zones(sid: str, me: dict = Depends(client_only)):
    await _my_site(sid, me)
    return [z async for z in db.b2b_zones.find({"site_id": sid, "status": "active"}, {"_id": 0, "qr_token": 0}).sort("created_at", 1)]


@zones_router.post("/office/sites/{sid}/zones")
async def add_zone(sid: str, body: ZoneIn, me: dict = Depends(client_only)):
    await _my_site(sid, me)
    if await db.b2b_zones.count_documents({"site_id": sid, "status": "active"}) >= MAX_ZONES:
        raise HTTPException(409, "That is the most QR codes for one site")
    z = {"id": uid(), "client_id": me["client_id"], "site_id": sid, "kind": body.kind, "name": " ".join(body.name.split()), "qr_token": secrets.token_urlsafe(12), "status": "active", "created_at": now_iso()}
    await db.b2b_zones.insert_one(z)
    await audit(me, "office_zone_created", "b2b_zone", z["id"])
    z.pop("_id", None)
    z.pop("qr_token")
    return z


@zones_router.delete("/office/zones/{zid}")
async def remove_zone(zid: str, me: dict = Depends(client_only)):
    await _my_zone(zid, me)
    await db.b2b_zones.update_one({"id": zid}, {"$set": {"status": "removed", "qr_token": secrets.token_urlsafe(12)}})
    return {"ok": True}


@zones_router.get("/office/zones/{zid}/qr")
async def zone_qr(zid: str, me: dict = Depends(client_only)):
    z = await _my_zone(zid, me)
    url = zone_url(z["qr_token"])
    return {"url": url, "rows": ["".join("1" if c else "0" for c in row) for row in _matrix(url)]}


@zones_router.post("/office/zones/{zid}/qr/rotate")
async def zone_rotate(zid: str, me: dict = Depends(client_only)):
    await _my_zone(zid, me)
    await db.b2b_zones.update_one({"id": zid}, {"$set": {"qr_token": secrets.token_urlsafe(12), "qr_rotated_at": now_iso()}})
    return await zone_qr(zid, me)


@zones_router.get("/office/zones/{zid}/qr.pdf")
async def zone_pdf(zid: str, me: dict = Depends(client_only)):
    z = await _my_zone(zid, me)
    site = await db.b2b_sites.find_one({"id": z["site_id"]}, {"_id": 0, "name": 1}) or {}
    title = "Washroom cleaning" if z["kind"] == "washroom" else "Supply restocking"
    return qr_page(title, f"{z['name']}", site.get("name", ""), zone_url(z["qr_token"]), STEPS[z["kind"]], f'{z["kind"]}-qr-{z["name"][:30].replace(" ", "-")}.pdf')


@zones_router.get("/office/sites/{sid}/qr")
async def site_qr(sid: str, me: dict = Depends(client_only)):
    await _my_site(sid, me)
    return await get_qr(sid, me)


@zones_router.post("/office/sites/{sid}/qr/rotate")
async def site_qr_rotate(sid: str, me: dict = Depends(client_only)):
    await _my_site(sid, me)
    return await rotate_qr(sid, me)


@zones_router.get("/office/sites/{sid}/qr.pdf")
async def site_qr_pdf(sid: str, me: dict = Depends(client_only)):
    s = await _my_site(sid, me)
    return qr_page("Scan to check in", me["client"]["name"], s["name"], qr_url(await ensure_token(s)), CHECKIN_STEPS, f'checkin-qr-{s["name"][:30].replace(" ", "-")}.pdf')


@zones_router.get("/office/visits")
async def visits(date: Optional[str] = None, me: dict = Depends(client_only)):
    d = date or today_ist().isoformat()
    rows = [_public_visit(v) async for v in db.b2b_visits.find({"client_id": me["client_id"], "date": d}, {"_id": 0}).sort("started_at", -1).limit(300)]
    return {"date": d, "visits": rows, "washroom": sum(1 for r in rows if r["kind"] == "washroom" and r["status"] == "done"),
            "supply": sum(1 for r in rows if r["kind"] == "supply" and r["status"] == "done"), "in_progress": sum(1 for r in rows if r["status"] == "in_progress")}


@zones_router.get("/office/supplies")
async def supplies(me: dict = Depends(client_only)):
    return {"items": await _catalog(me["client_id"]), "custom": me["client"].get("supply_items") or [], "units": list(UNITS)}


@zones_router.put("/office/supplies")
async def save_supplies(body: SupplyIn, me: dict = Depends(client_only)):
    out = []
    for it in body.items:
        name, unit = " ".join(str(it.get("item", "")).split())[:60], str(it.get("unit", ""))
        if name and unit in UNITS:
            out.append({"item": name, "unit": unit})
    await db.b2b_clients.update_one({"id": me["client_id"]}, {"$set": {"supply_items": out}})
    return {"custom": out}
