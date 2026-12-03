"""Crew running a vendor's job. A crew member sees the same job screen as TezHelp's own partners: steps, start code, photos, completion.

The job itself stays a vendor lead (quote, payment, start code, 24-hour re-do, payout all unchanged). Assigning crew only decides who goes to the customer.
"""
import hmac
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only
    from backend.uploads import store_image
    from backend.vendors import vendor_only
    import backend.vendors as V
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only
    from uploads import store_image
    from vendors import vendor_only
    import vendors as V

crew_jobs_router = APIRouter(prefix="/api")
STEP_ORDER = ["assigned", "on_the_way", "arrived", "started", "completed"]
ASSIGNABLE_PROGRESS = ("", "assigned", "on_the_way")
STATUS_MAP = {"won": "confirmed", "started": "in_progress", "redo_requested": "in_progress", "work_done": "completed", "confirmed": "completed"}
STEP_MSG = {"on_the_way": ("Your provider is on the way", "{name} is heading to your home."),
            "arrived": ("Your provider has arrived", "{name} is at your door. Share your start code to begin.")}


async def crew_only(user: dict = Depends(partner_only)) -> dict:
    if (user.get("partner") or {}).get("type") != "crew":
        raise HTTPException(403, "Crew only")
    return user


def _ist(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat((iso or "").replace("Z", "+00:00")).astimezone(IST)
    except ValueError:
        return None


async def job_view(l: dict) -> dict:
    r = await db.te_requests.find_one({"_id": l["request_id"]}) or {}
    home = await db.households.find_one({"id": r.get("home_id")}, {"_id": 0}) or {}
    cust = await db.users.find_one({"id": r.get("customer_id")}, {"_id": 0, "name": 1, "mobile": 1}) or {}
    sch = l.get("schedule") or {}
    st = _ist(sch.get("start_at"))
    en = _ist(sch.get("end_at"))
    progress = l.get("progress") or "assigned"
    if l["status"] in ("work_done", "confirmed"):
        progress = "completed"
    elif l["status"] == "started" and progress in ("assigned", "on_the_way", "arrived"):
        progress = "started"
    elif l["status"] == "redo_requested" and progress == "arrived":
        progress = "started"        # a warranty visit needs no new code once they are at the door
    ack = (l.get("crew_ack") or {}).get("status") or "accepted"
    fb = l.get("feedback")
    return {"id": l["id"], "kind": "lead", "code": l.get("booking_code") or l["id"][:8].upper(),
            "service_name": " · ".join(x for x in [(r.get("category") or "Job").replace("_", " ").title(), (r.get("subcategory") or "").replace("_", " ").title()] if x),
            "date": st.date().isoformat() if st else today_ist().isoformat(), "slot": st.strftime("%H:%M") if st else "09:00",
            "time_label": f"{st.strftime('%a %-d %b, %H:%M')}–{en.strftime('%H:%M')}" if st and en else "Time to be agreed with the customer",
            "duration_mins": int((en - st).total_seconds() // 60) if st and en else 0, "status": STATUS_MAP.get(l["status"], "confirmed"), "progress": progress,
            "customer_name": cust.get("name") or "Customer", "customer_mobile": cust.get("mobile") or "", "notes": r.get("description", ""), "lines": [],
            "photos": l.get("photos") or [],
            "address": ", ".join(x for x in (home.get("flat"), home.get("society"), home.get("address"), home.get("locality"), home.get("city"), home.get("pincode")) if x),
            "access_instructions": home.get("access_instructions", ""), "preferences": "",
            "ack": ack, "can_decline": l["status"] == "won" and progress in ("assigned",), "otp_locked": int((l.get("otp") or {}).get("attempts", 0)) >= V.OTP_MAX_TRIES,
            "otp_len": 6, "review": {"rating": fb["rating"], "comment": fb.get("comment", "")} if fb else None}


async def jobs_for(user: dict) -> dict:
    leads = await db.vendor_leads.find({"crew_id": user["id"], "status": {"$in": list(V.WON_FAMILY)}}, {"_id": 0}).sort("awarded_at", -1).to_list(200)
    today = today_ist().isoformat()
    views = []
    for l in leads:
        v = await job_view(l)
        v["extras"] = await db.lead_extras.find({"lead_id": l["id"]}, {"_id": 0, "comparison": 0, "customer_price_inr": 0, "history": 0}).sort("created_at", 1).to_list(20)
        views.append(v)
    views.sort(key=lambda j: (j["date"], j["slot"]))
    return {"today": [j for j in views if j["date"] == today],
            "upcoming": [j for j in views if j["date"] > today],
            "recent": [j for j in reversed(views) if j["date"] < today][:20]}


async def _lead(lid: str, user: dict) -> dict:
    l = await db.vendor_leads.find_one({"id": lid, "crew_id": user["id"]})
    if not l:
        raise HTTPException(404, "Job not found")
    return l


# ------------------------------------------------------------------ assigning
async def assign_crew(lead: dict, crew: dict, by: str, accept: bool = False) -> None:
    if lead["status"] not in ("won", "redo_requested"):
        raise HTTPException(409, "Crew can be assigned to a booked job that hasn't been completed")
    if lead["status"] == "won" and (lead.get("progress") or "") not in ASSIGNABLE_PROGRESS:
        raise HTTPException(409, "The crew member is already at the customer's home. Ask TezHelp to change it.")
    ack = {"status": "accepted", "at": now_iso(), "by": by} if accept else {"status": "pending", "asked_at": now_iso()}
    await db.vendor_leads.update_one({"id": lead["id"]}, {"$set": {"crew_id": crew["id"], "crew_name": crew["name"], "crew_photo": (crew.get("partner") or {}).get("photo_url", ""),
                                                                   "progress": "assigned", "crew_ack": ack, "needs_admin": False},
                                                         "$push": {"updates": {"at": now_iso(), "text": f"Assigned to {crew['name']} ({by})", "done": False}}})
    await V.log_event(lead["request_id"], by, "crew_assigned", f"Your provider assigned {crew['name'].split(' ')[0]} to your job", lead["id"], customer_visible=True)
    await notify(crew["id"], "booking_update", "New job assigned", "Open the TezHelp app to see the details and accept it.", "/partner")


async def _crew_of(vendor_id: str, cid: str) -> dict:
    c = await db.users.find_one({"id": cid, "role": "partner", "status": "active", "partner.type": "crew", "partner.vendor_id": vendor_id})
    if not c:
        raise HTTPException(400, "Choose an active crew member of this vendor")
    return c


class AssignIn(BaseModel):
    crew_id: str
    accept: bool = False      # admin only: already agreed with the crew member


@crew_jobs_router.post("/vendor/leads/{lid}/assign")
async def vendor_assign(lid: str, body: AssignIn, user: dict = Depends(vendor_only)):
    lead = await V._my_lead(lid, user)
    await assign_crew(lead, await _crew_of(user["id"], body.crew_id), "vendor")
    return await V.lead_view(await db.vendor_leads.find_one({"id": lid}))


@crew_jobs_router.post("/admin/vendor-leads/{lid}/assign")
async def admin_assign(lid: str, body: AssignIn, admin: dict = Depends(admin_only)):
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Lead not found")
    await assign_crew(lead, await _crew_of(lead["vendor_id"], body.crew_id), "admin", accept=body.accept)
    await audit(admin, "crew_assigned", "vendor_lead", lid, {"crew": body.crew_id, "accepted": body.accept})
    return {"ok": True}


@crew_jobs_router.get("/admin/vendor-leads/{lid}/crew-options")
async def crew_options(lid: str, admin: dict = Depends(admin_only)):
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Lead not found")
    return [{"id": u["id"], "name": u["name"], "employment": (u.get("partner") or {}).get("engagement")}
            async for u in db.users.find({"role": "partner", "status": "active", "partner.type": "crew", "partner.vendor_id": lead["vendor_id"]}, {"_id": 0, "id": 1, "name": 1, "partner": 1})]


# ------------------------------------------------------------------ crew replies
@crew_jobs_router.post("/partner/leads/{lid}/accept")
async def accept(lid: str, user: dict = Depends(crew_only)):
    l = await _lead(lid, user)
    res = await db.vendor_leads.update_one({"id": lid, "crew_id": user["id"], "crew_ack.status": "pending"}, {"$set": {"crew_ack.status": "accepted", "crew_ack.at": now_iso()}})
    if res.modified_count:
        await V.log_event(l["request_id"], "crew", "crew_accepted", f"{user['name'].split(' ')[0]} accepted the job", lid, customer_visible=True)
        await notify(l["vendor_id"], "booking_update", "Crew accepted the job", f"{user['name']} will do it.", "/partner")
    return await job_view(await db.vendor_leads.find_one({"id": lid}))


class DeclineIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@crew_jobs_router.post("/partner/leads/{lid}/decline")
async def decline(lid: str, body: DeclineIn, user: dict = Depends(crew_only)):
    l = await _lead(lid, user)
    if l["status"] != "won" or (l.get("progress") or "assigned") != "assigned":
        raise HTTPException(409, "This job has already started, so please call your vendor instead")
    await db.vendor_leads.update_one({"id": lid}, {"$unset": {"crew_id": "", "crew_name": "", "crew_ack": "", "crew_photo": ""}, "$set": {"progress": "", "needs_admin": True},
                                                  "$addToSet": {"declined_crew": user["id"]}, "$push": {"updates": {"at": now_iso(), "text": f"{user['name']} declined: {body.reason.strip()[:100]}", "done": False}}})
    await notify(l["vendor_id"], "booking_update", "Crew declined a job", f"{user['name']}: {body.reason.strip()[:100]}. Please assign someone else.", "/partner")
    return {"ok": True}


# ------------------------------------------------------------------ steps
class ProgressIn(BaseModel):
    step: Literal["on_the_way", "arrived", "started", "completed"]
    otp: Optional[str] = Field(default=None, max_length=8)


async def _verify_code(l: dict, code: str | None, who: str) -> None:
    otp = l.get("otp") or {}
    if int(otp.get("attempts", 0)) >= V.OTP_MAX_TRIES:
        raise HTTPException(423, "Too many wrong codes. Ask the customer to generate a new one, or contact TezHelp.")
    exp = V._parse(otp.get("expires_at"))
    if exp and exp < V._now():
        raise HTTPException(410, "This code has expired. Ask the customer to generate a new one.")
    if not code or not hmac.compare_digest(str(code), V.otp_code(l["id"], int(otp.get("counter", 1)))):
        res = await db.vendor_leads.find_one_and_update({"id": l["id"]}, {"$inc": {"otp.attempts": 1}}, return_document=True)
        tries = int((res.get("otp") or {}).get("attempts", 1))
        await V.log_event(l["request_id"], "crew", "otp_failed", f"Wrong start code ({tries}/{V.OTP_MAX_TRIES}) by {who}", l["id"])
        if tries >= V.OTP_MAX_TRIES:
            await db.vendor_leads.update_one({"id": l["id"]}, {"$set": {"needs_admin": True}})
            for a in await V._admins():
                await notify(a, "booking_update", "Start code locked", "A crew member entered the wrong start code 5 times.", "/admin")
        raise HTTPException(400, "That code isn't right." + ("" if tries < V.OTP_MAX_TRIES else " It is now locked."))


@crew_jobs_router.post("/partner/leads/{lid}/progress")
async def progress(lid: str, body: ProgressIn, user: dict = Depends(crew_only)):
    l = await _lead(lid, user)
    if (l.get("crew_ack") or {}).get("status") == "pending":
        raise HTTPException(409, "Accept the job first")
    if l["status"] not in ("won", "started", "redo_requested"):
        raise HTTPException(400, "This job is no longer open")
    redo = l["status"] == "redo_requested"
    cur = l.get("progress") or "assigned"
    cur = cur if cur in STEP_ORDER else "assigned"
    if redo and cur == "arrived":
        cur = "started"        # a warranty visit continues work that was started with the customer's code, so no new code
    if STEP_ORDER.index(body.step) != STEP_ORDER.index(cur) + 1:
        raise HTTPException(400, "This step is already done" if STEP_ORDER.index(body.step) <= STEP_ORDER.index(cur) else "Please complete the previous step first")
    st = _ist((l.get("schedule") or {}).get("start_at"))
    if st and st.date().isoformat() > today_ist().isoformat():
        raise HTTPException(400, "You can update this job only on its day")
    photos = l.get("photos") or []
    rid = l["request_id"]
    r = await db.te_requests.find_one({"_id": rid}) or {}
    if body.step == "started":
        if not any(p.get("kind") == "before" for p in photos):
            raise HTTPException(400, "Add a before photo first")
        await _verify_code(l, body.otp, user["name"])
        await V._start(l, "customer code", f"crew {user['name']}")
        await db.vendor_leads.update_one({"id": lid}, {"$set": {"progress": "started", "started_by_crew_at": now_iso()}})
    elif body.step == "completed":
        if not any(p.get("kind") == "after" for p in photos):
            raise HTTPException(400, "Add an after photo first")
        if await db.lead_extras.count_documents({"lead_id": lid, "status": {"$in": ["pending_admin", "pending_customer"]}}):
            raise HTTPException(400, "Extra work is still waiting for approval. Cancel it or wait for the customer before you finish.")
        upd = {"status": "work_done", "done_at": now_iso(), "needs_admin": False, "progress": "completed", **({"redo_done_at": now_iso()} if redo else {})}
        await db.vendor_leads.update_one({"id": lid}, {"$set": upd, "$push": {"updates": {"at": now_iso(), "text": f"Completed by {user['name']}", "done": True}}})
        await V._te_sync(rid, "completed", "Work completed")
        await V.log_event(rid, "crew", "work_done", f"Work marked done by {user['name'].split(' ')[0]}", lid, customer_visible=True)
        await notify(r.get("customer_id", ""), "booking_update", "Work is done", "Please confirm it and leave feedback. You can ask for a re-do for 24 hours.", "/te-requests")
        await notify(l["vendor_id"], "booking_update", "Crew finished a job", f"{user['name']} marked the job done.", "/partner")
    else:
        await db.vendor_leads.update_one({"id": lid}, {"$set": {"progress": body.step, f"{body.step}_at": now_iso()}})
        title, msg = STEP_MSG[body.step]
        await V.log_event(rid, "crew", body.step, f"{user['name'].split(' ')[0]}: {body.step.replace('_', ' ')}", lid, customer_visible=True)
        await notify(r.get("customer_id", ""), "booking_update", title, msg.format(name=user["name"].split(" ")[0]), "/te-requests", dedupe=f"crew:{lid}:{body.step}")
    return await job_view(await db.vendor_leads.find_one({"id": lid}))


@crew_jobs_router.post("/partner/leads/{lid}/photos")
async def photo(lid: str, kind: Literal["before", "after"] = "before", file: UploadFile = File(...), user: dict = Depends(crew_only)):
    l = await _lead(lid, user)
    if len(l.get("photos") or []) >= 12:
        raise HTTPException(400, "Up to 12 photos per job")
    r = await store_image(file, user, "photo")
    p = {"kind": kind, "url": r["url"], "at": now_iso(), "by": user["id"]}
    await db.vendor_leads.update_one({"id": lid}, {"$push": {"photos": p}})
    return p
