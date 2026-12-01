"""HTTP surface of the Home Management Engine.

  customer  /api/home/...          household owner only (or the assigned inspector, while an inspection is open)
  inspector /api/home/pro/...      role partner, own assigned inspections only
  admin     /api/admin/home/...    role admin
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

try:
    from backend import core as C
    from backend.core import admin_user, current_user
except ModuleNotFoundError:  # pragma: no cover
    import core as C  # type: ignore
    from core import admin_user, current_user  # type: ignore

from . import logic as L
from . import service as S

home_router = APIRouter(prefix="/api/home")
admin_home_router = APIRouter(prefix="/api/admin/home")


class _B(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Pos(_B):
    x: int
    y: int
    w: int = Field(ge=1)
    h: int = Field(ge=1)


class RoomIn(_B):
    name: str = Field(default="", max_length=60)
    type: str
    floor: int = Field(default=0, ge=0, le=20)
    size_sqft: Optional[int] = Field(default=None, ge=1, le=20000)
    notes: str = Field(default="", max_length=500)
    service_preferences: str = Field(default="", max_length=300)
    pos: Optional[Pos] = None


class RoomPatch(_B):
    name: Optional[str] = Field(default=None, max_length=60)
    floor: Optional[int] = Field(default=None, ge=0, le=20)
    size_sqft: Optional[int] = Field(default=None, ge=1, le=20000)
    notes: Optional[str] = Field(default=None, max_length=500)
    service_preferences: Optional[str] = Field(default=None, max_length=300)
    pos: Optional[Pos] = None


class DetailsIn(_B):
    home_type: Optional[str] = Field(default=None, max_length=30)
    size_sqft: Optional[int] = Field(default=None, ge=50, le=50000)
    occupants: Optional[int] = Field(default=None, ge=1, le=50)
    preferred_contact: Optional[str] = Field(default=None, max_length=30)
    service_hours: Optional[str] = Field(default=None, max_length=60)
    access_instructions: Optional[str] = Field(default=None, max_length=400)
    preferences: Optional[str] = Field(default=None, max_length=400)


class AddressIn(_B):
    name: Optional[str] = Field(default=None, max_length=60)
    flat: str = Field(min_length=1, max_length=60)
    society: str = Field(min_length=2, max_length=120)
    address: str = Field(default="", max_length=240)
    locality: str = Field(min_length=2, max_length=120)
    city: str = Field(default="Gurugram", max_length=60)
    pincode: str = Field(min_length=4, max_length=10)


class AssetIn(_B):
    category: str
    label: str = Field(default="", max_length=60)
    brand: str = Field(default="", max_length=60)
    model: str = Field(default="", max_length=60)
    installed_on: Optional[str] = None
    last_service_on: Optional[str] = None
    warranty_until: Optional[str] = None
    interval_days: Optional[int] = Field(default=None, ge=7, le=3650)
    room_id: Optional[str] = None
    notes: str = Field(default="", max_length=500)


class AssetPatch(_B):
    label: Optional[str] = Field(default=None, max_length=60)
    brand: Optional[str] = Field(default=None, max_length=60)
    model: Optional[str] = Field(default=None, max_length=60)
    installed_on: Optional[str] = None
    last_service_on: Optional[str] = None
    warranty_until: Optional[str] = None
    interval_days: Optional[int] = Field(default=None, ge=7, le=3650)
    room_id: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class ServiceDoneIn(_B):
    on: str
    note: str = Field(default="", max_length=200)


class FreeForm(BaseModel):
    """Bathroom/kitchen profile fields: unknown keys are ignored by the service layer's allow-list."""
    model_config = ConfigDict(extra="allow")


class SlotIn(_B):
    date: str
    slot: str


class ScheduleIn(_B):
    weekdays: list[int] = Field(default_factory=list, max_length=7)
    time: str = Field(default="", max_length=5)


class ChecklistIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sections: Optional[dict] = None
    maintenance: Optional[dict] = None
    recommendations: Optional[list[dict]] = None


def _src(user: dict) -> str:
    return {"partner": "inspection", "admin": "admin"}.get(user.get("role"), "customer")


# ------------------------------------------------------------------ customer: overview
@home_router.get("/households")
async def my_homes(user: dict = Depends(current_user)):
    hs = await C.db.households.find({"user_id": user["id"], "archived": {"$ne": True}}, {"_id": 0}).sort("created_at", 1).to_list(20)
    return [{"id": h["id"], "name": h.get("name"), "complete": S.address_complete(h)} for h in hs]


@home_router.get("/overview")
async def overview(household_id: Optional[str] = None, user: dict = Depends(current_user)):
    if not household_id:
        hh = await C.db.households.find_one({"user_id": user["id"], "archived": {"$ne": True}}, {"_id": 0}, sort=[("created_at", 1)])
        if not hh:
            raise HTTPException(404, "No household yet")
    else:
        hh = await S.household_for(user, household_id)
    return await S.household_state(hh)


@home_router.put("/{hid}/address")
async def put_address(hid: str, body: AddressIn, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    return await S.fill_address(hid, body.model_dump(exclude_none=True))


@home_router.put("/{hid}/details")
async def put_details(hid: str, body: DetailsIn, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    await S.save_details(hid, body.model_dump(exclude_none=True))
    return await S.household_state(await S.household_for(user, hid))


# rooms ------------------------------------------------------------------
@home_router.post("/{hid}/rooms")
async def post_room(hid: str, body: RoomIn, user: dict = Depends(current_user)):
    await S.household_for(user, hid)
    return await S.add_room(hid, body.model_dump())


@home_router.put("/{hid}/rooms/{rid}")
async def put_room(hid: str, rid: str, body: RoomPatch, user: dict = Depends(current_user)):
    await S.household_for(user, hid)
    return await S.update_room(hid, rid, body.model_dump(exclude_unset=True))


@home_router.delete("/{hid}/rooms/{rid}")
async def del_room(hid: str, rid: str, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    await S.delete_room(hid, rid)
    return {"ok": True}


@home_router.put("/{hid}/bathrooms/{bid}")
async def put_bath(hid: str, bid: str, body: FreeForm, user: dict = Depends(current_user)):
    await S.household_for(user, hid)
    return await S.update_profile_entity("home_bathrooms", S.BATH_FIELDS, hid, bid, body.model_dump(), source=_src(user))


@home_router.put("/{hid}/kitchens/{kid}")
async def put_kitchen(hid: str, kid: str, body: FreeForm, user: dict = Depends(current_user)):
    await S.household_for(user, hid)
    return await S.update_profile_entity("home_kitchens", S.KITCHEN_FIELDS, hid, kid, body.model_dump(), source=_src(user))


# assets -----------------------------------------------------------------
@home_router.post("/{hid}/assets")
async def post_asset(hid: str, body: AssetIn, user: dict = Depends(current_user)):
    await S.household_for(user, hid)
    return await S.add_asset(hid, body.model_dump(), source=_src(user))


@home_router.put("/{hid}/assets/{aid}")
async def put_asset(hid: str, aid: str, body: AssetPatch, user: dict = Depends(current_user)):
    await S.household_for(user, hid)
    return await S.update_asset(hid, aid, body.model_dump(exclude_unset=True))


@home_router.post("/{hid}/assets/{aid}/service")
async def asset_service(hid: str, aid: str, body: ServiceDoneIn, user: dict = Depends(current_user)):
    await S.household_for(user, hid)
    return await S.record_service(hid, aid, body.on, body.note, _src(user))


@home_router.delete("/{hid}/assets/{aid}")
async def del_asset(hid: str, aid: str, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    await S.delete_asset(hid, aid)
    return {"ok": True}


# care plan + schedule ----------------------------------------------------
@home_router.post("/{hid}/care-plan/generate")
async def gen_plan(hid: str, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    return await S.generate_care_plan(hid, reason="customer_request")


@home_router.post("/{hid}/care-plan/items/{idx}/confirm")
async def confirm_item(hid: str, idx: int, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    return await S.accept_care_item(hid, user, idx)


@home_router.put("/{hid}/schedule")
async def put_schedule(hid: str, body: ScheduleIn, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    return await S.save_schedule(hid, user, body.model_dump())


@home_router.post("/{hid}/tasks/{tid}/dismiss")
async def dismiss_task(hid: str, tid: str, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    t = await C.db.home_visit_tasks.find_one({"id": tid, "household_id": hid, "status": {"$in": ["proposed", "needs_scheduling", "customer_confirmed"]}})
    if not t:
        raise HTTPException(404, "Task not found")
    await C.db.home_visit_tasks.update_one({"id": tid}, {"$set": {"status": "dismissed"}})
    if t.get("series_id"):      # "Not now" on a repeat visit skips that one visit; the series continues
        try:
            from backend.booking_series import skip_occurrence
        except ModuleNotFoundError:
            from booking_series import skip_occurrence
        await skip_occurrence(t["series_id"])
    return {"ok": True}


# inspection (customer) ---------------------------------------------------
@home_router.get("/inspection/slots")
async def slots(user: dict = Depends(current_user)):
    return await S.inspection_slots()


@home_router.post("/{hid}/inspection")
async def book_inspection(hid: str, body: SlotIn, user: dict = Depends(current_user)):
    hh = await S.owner_only(user, hid)
    return await S.schedule_inspection(hh, user, body.date, body.slot)


@home_router.post("/{hid}/inspection/{iid}/reschedule")
async def resched_inspection(hid: str, iid: str, body: SlotIn, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    if not await C.db.home_inspections.find_one({"id": iid, "household_id": hid}):
        raise HTTPException(404, "Inspection not found")
    return await S.reschedule_inspection(iid, user, body.date, body.slot)


@home_router.post("/{hid}/inspection/{iid}/cancel")
async def cancel_insp(hid: str, iid: str, user: dict = Depends(current_user)):
    await S.owner_only(user, hid)
    if not await C.db.home_inspections.find_one({"id": iid, "household_id": hid}):
        raise HTTPException(404, "Inspection not found")
    return await S.cancel_inspection(iid, user)


# inspector (partner role) -------------------------------------------------
async def pro_user(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "partner":
        raise HTTPException(403, "Partners only")
    return user


@home_router.get("/pro/inspections")
async def pro_list(user: dict = Depends(pro_user)):
    return await C.db.home_inspections.find({"pro_id": user["id"], "status": {"$in": [*S.OPEN_INSPECTION, "completed"]}}, {"_id": 0}).sort("date", 1).to_list(50)


@home_router.get("/pro/inspections/{iid}")
async def pro_get(iid: str, user: dict = Depends(pro_user)):
    insp = await C.db.home_inspections.find_one({"id": iid, "pro_id": user["id"]}, {"_id": 0})
    if not insp:
        raise HTTPException(404, "Inspection not found")
    hh = await C.db.households.find_one({"id": insp["household_id"]}, {"_id": 0})
    st = await S.household_state(hh)
    return {"inspection": insp, "rooms": st["rooms"], "bathrooms": st["bathrooms"], "kitchens": st["kitchens"], "assets": st["assets"],
            "household": {k: hh.get(k) for k in ("name", "flat", "society", "address", "locality", "city", "pincode", "access_instructions")},
            "gaps": await S.completion_gaps(insp)}


@home_router.post("/pro/inspections/{iid}/start")
async def pro_start(iid: str, user: dict = Depends(pro_user)):
    return await S.start_inspection(iid, user)


@home_router.put("/pro/inspections/{iid}/checklist")
async def pro_checklist(iid: str, body: ChecklistIn, user: dict = Depends(pro_user)):
    return await S.save_checklist(iid, user, body.model_dump(exclude_none=True))


@home_router.post("/pro/inspections/{iid}/complete")
async def pro_complete(iid: str, user: dict = Depends(pro_user)):
    return await S.complete_inspection(iid, user)


# ------------------------------------------------------------------ admin
class AssignIn(_B):
    pro_id: str


class ExtraIn(_B):
    reason: str = Field(min_length=5, max_length=200)


class ReadyIn(_B):
    force: bool = False
    reason: str = Field(default="", max_length=300)


class AdminSlotIn(_B):
    date: str
    slot: str


@admin_home_router.get("/households")
async def admin_households(q: str = "", flt: str = "", admin: dict = Depends(admin_user)):
    rows = []
    users = {u["id"]: u async for u in C.db.users.find({}, {"_id": 0, "id": 1, "name": 1, "mobile": 1})}
    async for m in C.db.memberships.find({"home_linked": True}, {"_id": 0}).sort("created_at", -1):
        hh = await C.db.households.find_one({"id": m["household_id"]}, {"_id": 0})
        if not hh:
            continue
        st = await S.household_state(hh)
        u = users.get(m["user_id"], {})
        days_left = (C.date.fromisoformat(m["end_date"]) - C.today_ist()).days if hasattr(C, "date") else 99
        row = {"household_id": hh["id"], "household": hh.get("name"), "customer": u.get("name"), "mobile": u.get("mobile"), "plan": (m.get("plan_snapshot") or {}).get("name"),
               "tier": st["tier"], "membership_status": m["status"], "lifecycle": st["lifecycle"], "score": st["score"], "ready": st["readiness"]["ready"],
               "inspection": (st["inspection"] or {}).get("status"), "renewal_due": days_left <= 7, "end_date": m["end_date"],
               "service_due": bool(st["maintenance_alerts"]), "membership_id": m["id"]}
        hay = f"{row['household']} {row['customer']} {row['mobile']} {hh.get('society')} {hh.get('pincode')}".lower()
        if q and q.lower() not in hay:
            continue
        ok = {"": True, "onboarding_incomplete": row["score"] < 60 and not row["ready"], "inspection_pending": row["lifecycle"] == "inspection_pending",
              "inspection_scheduled": row["inspection"] == "scheduled", "operational": row["ready"], "active": row["membership_status"] == "active",
              "renewal_due": row["renewal_due"], "expired": row["membership_status"] == "expired", "service_due": row["service_due"]}.get(flt)
        if ok is None:
            raise HTTPException(400, "Unknown filter")
        if ok:
            rows.append(row)
    return rows


@admin_home_router.get("/households/{hid}")
async def admin_household(hid: str, admin: dict = Depends(admin_user)):
    hh = await S.household_for(admin, hid)
    st = await S.household_state(hh, for_admin=True)
    st["inspections"] = await C.db.home_inspections.find({"household_id": hid}, {"_id": 0}).sort("created_at", -1).to_list(10)
    st["owner"] = await C.db.users.find_one({"id": hh["user_id"]}, {"_id": 0, "name": 1, "mobile": 1, "email": 1})
    return st


@admin_home_router.put("/households/{hid}/details")
async def admin_details(hid: str, body: DetailsIn, admin: dict = Depends(admin_user)):
    await S.household_for(admin, hid)
    await S.save_details(hid, body.model_dump(exclude_none=True))
    await C.audit(admin, "home_details_edited", "household", hid, {})
    return await S.household_state(await S.household_for(admin, hid))


@admin_home_router.post("/households/{hid}/inspection")
async def admin_schedule(hid: str, body: AdminSlotIn, admin: dict = Depends(admin_user)):
    hh = await S.household_for(admin, hid)
    return await S.schedule_inspection(hh, admin, body.date, body.slot, by_admin=True)


@admin_home_router.post("/inspections/{iid}/reschedule")
async def admin_resched(iid: str, body: AdminSlotIn, admin: dict = Depends(admin_user)):
    return await S.reschedule_inspection(iid, admin, body.date, body.slot, force=True)


@admin_home_router.post("/inspections/{iid}/assign")
async def admin_assign(iid: str, body: AssignIn, admin: dict = Depends(admin_user)):
    return await S.assign_inspector(iid, body.pro_id, admin)


@admin_home_router.post("/inspections/{iid}/start")
async def admin_start(iid: str, admin: dict = Depends(admin_user)):
    return await S.start_inspection(iid, admin)


@admin_home_router.put("/inspections/{iid}/checklist")
async def admin_checklist(iid: str, body: ChecklistIn, admin: dict = Depends(admin_user)):
    return await S.save_checklist(iid, admin, body.model_dump(exclude_none=True))


@admin_home_router.post("/inspections/{iid}/complete")
async def admin_complete(iid: str, admin: dict = Depends(admin_user)):
    return await S.complete_inspection(iid, admin)


@admin_home_router.post("/households/{hid}/extra-inspection")
async def admin_extra(hid: str, body: ExtraIn, admin: dict = Depends(admin_user)):
    return await S.grant_extra_inspection(hid, admin, body.reason)


@admin_home_router.post("/households/{hid}/ready")
async def admin_ready(hid: str, body: ReadyIn, admin: dict = Depends(admin_user)):
    return await S.mark_ready(hid, admin, body.force, body.reason)


@admin_home_router.post("/households/{hid}/care-plan/generate")
async def admin_plan(hid: str, admin: dict = Depends(admin_user)):
    await S.household_for(admin, hid)
    return await S.generate_care_plan(hid, reason="admin")


@admin_home_router.get("/settings")
async def get_settings(admin: dict = Depends(admin_user)):
    return {"effective": await S.cfg(), "overrides": await S.raw_overrides()}


@admin_home_router.put("/settings")
async def put_settings(body: dict, admin: dict = Depends(admin_user)):
    allowed = set(L.DEFAULTS)
    bad = set(body) - allowed
    if bad:
        raise HTTPException(400, f"Unknown settings: {sorted(bad)}")
    w = (body.get("weights") or {})
    if w and (set(w) - set(L.DEFAULTS["weights"]) or any(not isinstance(v, (int, float)) or v < 0 for v in w.values())):
        raise HTTPException(400, "weights must be non-negative numbers for: " + ", ".join(L.DEFAULTS["weights"]))
    for k, v in body.items():
        await C.db.settings.update_one({"id": "global"}, {"$set": {f"home_engine.{k}": v}}, upsert=True)
    await C.audit(admin, "home_settings_changed", "settings", "home_engine", {"keys": sorted(body)})
    return {"effective": await S.cfg()}


@admin_home_router.post("/reminders/run")
async def admin_run_reminders(admin: dict = Depends(admin_user)):
    return {"sent": await S.run_home_reminders(), "visits_proposed": await S.propose_visits()}


def include_home(app) -> None:
    app.include_router(home_router)
    app.include_router(admin_home_router)


async def home_loop_pass() -> None:
    """Called from the app's reminder loop; failures are logged by the caller and never stop the loop."""
    await S.run_home_reminders()
    await S.propose_visits()
