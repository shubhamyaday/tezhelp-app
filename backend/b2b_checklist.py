"""Daily checklists for office sites.

Each site has a template (what must be done, where, whether a photo is needed). The first time anyone looks at a working day, a run is
created from the template and frozen, so editing the template later never rewrites history. Staff tick tasks off only after they have
checked in, and a task that needs proof cannot be ticked without a photo.
"""
from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, field_validator

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only
    from backend.uploads import store_image
    from backend.b2b_attendance import _day, ensure_day, ist_now
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only
    from uploads import store_image
    from b2b_attendance import _day, ensure_day, ist_now

checklist_router = APIRouter(prefix="/api")

MAX_ITEMS = 40

DEFAULT_TEMPLATE = [
    {"title": "Sweep and mop all floors", "area": "Floors", "days": [], "photo_required": False},
    {"title": "Dust desks, cabins and shelves", "area": "Work areas", "days": [], "photo_required": False},
    {"title": "Empty bins and replace liners", "area": "Work areas", "days": [], "photo_required": False},
    {"title": "Clean and refill washrooms (soap, tissue, freshener)", "area": "Washrooms", "days": [], "photo_required": True},
    {"title": "Clean pantry counter, sink and fridge outside", "area": "Pantry", "days": [], "photo_required": True},
    {"title": "Wipe glass doors and reception", "area": "Reception", "days": [], "photo_required": False},
    {"title": "Clean conference room and push in chairs", "area": "Meeting rooms", "days": [], "photo_required": False},
    {"title": "Deep scrub washroom floors and fittings", "area": "Washrooms", "days": [5], "photo_required": True},
]


class Item(BaseModel):
    id: str = ""
    title: str = Field(min_length=2, max_length=80)
    area: str = Field(default="", max_length=30)
    days: List[int] = []                      # empty = every working day of the site
    photo_required: bool = False

    @field_validator("days")
    @classmethod
    def _days(cls, v):
        d = sorted({int(x) for x in v})
        if any(x < 0 or x > 6 for x in d):
            raise ValueError("Days must be 0 (Monday) to 6 (Sunday)")
        return d


class TemplateIn(BaseModel):
    items: List[Item] = Field(max_length=MAX_ITEMS)


def _clean(items: List[Item]) -> list:
    out, seen = [], set()
    for it in items:
        d = it.model_dump()
        d["title"] = " ".join(d["title"].split())
        d["area"] = " ".join(d["area"].split())
        if not d["id"] or d["id"] in seen:
            d["id"] = uid()
        seen.add(d["id"])
        out.append(d)
    return out


@checklist_router.get("/admin/b2b/checklist-template")
async def default_template(admin: dict = Depends(admin_only)):
    return {"items": DEFAULT_TEMPLATE}


@checklist_router.put("/admin/b2b/sites/{sid}/checklist")
async def save_template(sid: str, body: TemplateIn, admin: dict = Depends(admin_only)):
    items = _clean(body.items)
    r = await db.b2b_sites.update_one({"id": sid}, {"$set": {"checklist": items}})
    if not r.matched_count:
        raise HTTPException(404, "Site not found")
    await audit(admin, "b2b_checklist_saved", "b2b_site", sid, {"items": len(items)})
    return {"items": items}


# ---------------------------------------------------------------- runs
async def ensure_run(site_id: str, d: str) -> Optional[dict]:
    run = await db.b2b_checklist_runs.find_one({"site_id": site_id, "date": d}, {"_id": 0})
    if run:
        return run
    site = await db.b2b_sites.find_one({"id": site_id}, {"_id": 0})
    if not site:
        return None
    wd = date.fromisoformat(d).weekday()
    items = [{"task_id": t["id"], "title": t["title"], "area": t.get("area", ""), "photo_required": bool(t.get("photo_required")), "done": False}
             for t in site.get("checklist", []) if not t.get("days") or wd in t["days"]]
    if not items:
        return None
    doc = {"id": uid(), "site_id": site_id, "client_id": site["client_id"], "date": d, "items": items, "created_at": now_iso()}
    await db.b2b_checklist_runs.update_one({"site_id": site_id, "date": d}, {"$setOnInsert": doc}, upsert=True)
    return await db.b2b_checklist_runs.find_one({"site_id": site_id, "date": d}, {"_id": 0})


def _counts(run: dict) -> dict:
    done = sum(1 for i in run["items"] if i["done"])
    total = len(run["items"])
    return {"done": done, "total": total, "pct": round(100 * done / total) if total else 0}


async def _names(run: dict) -> dict:
    site = await db.b2b_sites.find_one({"id": run["site_id"]}, {"_id": 0, "name": 1}) or {}
    client = await db.b2b_clients.find_one({"id": run["client_id"]}, {"_id": 0, "name": 1}) or {}
    return {"site_name": site.get("name", ""), "client_name": client.get("name", "")}


# ---------------------------------------------------------------- partner
@checklist_router.get("/partner/checklist/today")
async def my_checklists(user: dict = Depends(partner_only)):
    d = today_ist().isoformat()
    await ensure_day(d, partner_id=user["id"])
    rows = await db.b2b_attendance.find({"partner_id": user["id"], "date": d, "status": {"$in": ["scheduled", "checked_in", "checked_out", "present"]}}, {"_id": 0}).to_list(20)
    out = []
    for site_id in dict.fromkeys(r["site_id"] for r in rows):
        run = await ensure_run(site_id, d)
        if not run:
            continue
        mine = next(r for r in rows if r["site_id"] == site_id)
        out.append({**run, **_counts(run), **await _names(run), "can_tick": mine["status"] == "checked_in"})
    return out


@checklist_router.post("/partner/checklist/{rid}/items/{task_id}")
async def tick(rid: str, task_id: str, done: bool = Form(True), note: str = Form(""), file: Optional[UploadFile] = File(None), user: dict = Depends(partner_only)):
    run = await db.b2b_checklist_runs.find_one({"id": rid}, {"_id": 0})
    if not run:
        raise HTTPException(404, "Checklist not found")
    if run["date"] != today_ist().isoformat():
        raise HTTPException(400, "This checklist is for another day")
    here = await db.b2b_attendance.find_one({"site_id": run["site_id"], "partner_id": user["id"], "date": run["date"]})
    if not here or here["status"] != "checked_in":
        raise HTTPException(403, "Check in at this site first")
    item = next((i for i in run["items"] if i["task_id"] == task_id), None)
    if not item:
        raise HTTPException(404, "Task not found")
    sets: dict = {}
    if done:
        photo = await store_image(file, user, "photo") if file is not None and file.filename else None
        if item["photo_required"] and not photo and not item.get("photo_url"):
            raise HTTPException(400, "This task needs a photo as proof")
        now_t = ist_now()
        marks = [datetime.fromisoformat(here["check_in"]["at"])] if (here.get("check_in") or {}).get("at") else []
        marks += [datetime.fromisoformat(i["done_at"]) for i in run["items"] if i.get("done_at") and i["task_id"] != task_id]
        started = max([m for m in marks if m <= now_t], default=None)          # started when the last task ended, or at check-in
        timing = {"items.$.started_at": started.isoformat(), "items.$.minutes": max(0, round((now_t - started).total_seconds() / 60))} if started else {}
        sets = {**timing, "items.$.done": True, "items.$.done_at": now_t.isoformat(), "items.$.done_by": user["id"], "items.$.done_by_name": user["name"], "items.$.note": " ".join(note.split())[:200]}
        if photo:
            sets["items.$.photo_url"] = photo["url"]
    else:
        sets = {"items.$.done": False, "items.$.started_at": None, "items.$.minutes": None, "items.$.done_at": None, "items.$.done_by": None, "items.$.done_by_name": None, "items.$.note": "", "items.$.photo_url": None}
    await db.b2b_checklist_runs.update_one({"id": rid, "items.task_id": task_id}, {"$set": sets})
    run = await db.b2b_checklist_runs.find_one({"id": rid}, {"_id": 0})
    return {**run, **_counts(run), **await _names(run), "can_tick": True}


# ---------------------------------------------------------------- admin
@checklist_router.get("/admin/b2b/checklists")
async def day_view(date: Optional[str] = None, admin: dict = Depends(admin_only)):
    d = _day(date)
    await ensure_day(d)
    site_ids = {r["site_id"] async for r in db.b2b_attendance.find({"date": d, "status": {"$ne": "leave"}}, {"site_id": 1})}
    runs = []
    for sid in site_ids:
        run = await ensure_run(sid, d)
        if run:
            runs.append({**run, **_counts(run), **await _names(run)})
    runs.sort(key=lambda r: (r["client_name"], r["site_name"]))
    total = sum(r["total"] for r in runs)
    done = sum(r["done"] for r in runs)
    return {"date": d, "runs": runs, "done": done, "total": total, "pct": round(100 * done / total) if total else 0}
