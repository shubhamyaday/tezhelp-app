"""HTTP surface of Tez, mounted into the existing app with `include_te(app)`.

Customer endpoints  /api/te/*          auth: TezHelp session (core.current_user)
Operations          /api/admin/te/*    auth: TezHelp admin (core.admin_user)
Agora -> Tez         /api/te/voice/llm/chat/completions   auth: per-session secret (never a user token)

Identity always comes from the verified session. Nothing in a request body or an LLM tool call can set it.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool  # noqa: F401  (kept for parity with the app's style)

try:
    from backend.core import admin_user, current_user, rate_limit
except ModuleNotFoundError:
    from core import admin_user, current_user, rate_limit

from .common import DomainError
from .lifecycle import Status
from .principal import Principal
from .runtime import Runtime, ensure_indexes, get_runtime
from .voice.session import last_user_text, sse_stream, utterance_key

STATUS_FOR_CODE = {"not_pending": 409, "price_changed": 409, "slot_unavailable": 409, "over_limit": 400, "daily_limit": 429,
                   "actions_disabled": 503, "not_found": 404, "forbidden": 403, "validation": 400, "member_only": 403, "no_home": 409,
                   "home_selection_required": 409, "conflict": 409, "invalid_state": 409, "approval_required": 409,
                   "proposal_required": 409, "busy": 409, "llm_unavailable": 503, "voice_disabled": 503,
                   "voice_unavailable": 503}


def rt() -> Runtime:
    return get_runtime()


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatIn(_Body):
    text: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(None, max_length=40)
    message_id: str | None = Field(None, max_length=64, description="Client-generated; makes retries safe")
    photo_ids: list[str] = Field(default_factory=list, max_length=3, description="Ids returned by POST /te/photo")


class ApproveIn(_Body):
    proposal_id: str = Field(max_length=20)
    confirmed_amount_inr: Decimal


class CancelIn(_Body):
    reason: str | None = Field(None, max_length=300)


class IssueIn(_Body):
    description: str = Field(min_length=5, max_length=600)


class VoiceStartIn(_Body):
    conversation_id: str | None = Field(None, max_length=40)


class TransitionIn(_Body):
    to: str
    note: str | None = Field(None, max_length=300)
    payment_reference: str | None = Field(None, max_length=80)
    scheduled_for: str | None = Field(None, max_length=80)


class ProposalIn(_Body):
    provider_name: str = Field(min_length=2, max_length=120)
    amount_inr: Decimal = Field(ge=0)
    description: str = Field(min_length=5, max_length=600)
    valid_until: datetime | None = None
    scheduled_for: str | None = Field(None, max_length=80)


class AssignIn(_Body):
    owner: str | None = Field(None, max_length=80)
    provider_name: str | None = Field(None, max_length=120)
    provider_id: str | None = Field(None, max_length=60)


class NoteIn(_Body):
    text: str = Field(min_length=1, max_length=1000)
    visibility: Literal["shared", "internal"] = "internal"


class TeSettingsIn(_Body):
    te_members_only: bool | None = None
    te_ops_sourced: list[dict] | None = Field(None, max_length=50)
    te_market_enabled: bool | None = None
    te_actions: dict | None = None
    te_autopilot_enabled: bool | None = None


te_router = APIRouter(prefix="/api/te")
te_admin_router = APIRouter(prefix="/api/admin/te")


def customer(user: dict) -> Principal:
    return Principal.from_user(user, as_customer=True)       # an admin chatting with Tez is a customer to Tez


async def te_settings_doc(r: Runtime) -> dict:
    return await r.db.settings.find_one({"id": "global"}, {"_id": 0, "te_members_only": 1, "te_ops_sourced": 1, "te_market_enabled": 1, "te_autopilot_enabled": 1}) or {}


async def require_access(r: Runtime, user: dict) -> None:
    if (await te_settings_doc(r)).get("te_members_only"):
        mv = await r.homes._membership(user["id"]) if r.homes._membership else None
        if not mv or mv.get("status") not in ("active", "paused"):
            raise DomainError("member_only", "MEMBER_ONLY")


# ================================================================== customer
@te_router.get("/config")
async def config(user: dict = Depends(current_user)):
    r = rt()
    s = await te_settings_doc(r)
    return {"name": "Tez", "members_only": bool(s.get("te_members_only")), "ready": r.orchestrator is not None,
            "voice_enabled": bool(r.settings.voice_enabled and r.voice._convo)}


async def load_photos(r: Runtime, user_id: str, ids: list[str]) -> list[dict]:
    """Only the customer's own uploads, read back for the model to look at. Anything missing is simply skipped."""
    if not ids:
        return []
    import base64
    try:
        from backend.uploads import get_object
    except ModuleNotFoundError:
        from uploads import get_object
    out = []
    for fid in ids[:3]:
        doc = await r.db.uploads.find_one({"id": fid, "owner_id": user_id, "deleted": {"$ne": True}})
        if not doc:
            continue
        try:
            raw = await run_in_threadpool(get_object, doc.get("storage") or "emergent", doc["path"])
        except Exception:  # noqa: BLE001
            continue
        out.append({"media_type": "image/jpeg", "data": base64.b64encode(raw).decode()})
    return out


@te_router.post("/photo")
async def upload_photo(request: Request, user: dict = Depends(current_user)):
    """A photo for Tez to look at (JPEG/PNG up to 10 MB, shrunk to 1600px). Private to the uploader."""
    from fastapi import UploadFile
    try:
        from backend.uploads import store_image
    except ModuleNotFoundError:
        from uploads import store_image
    rate_limit(request, f"tephoto:{user['id']}", 20, 3600, per_ip=False)
    form = await request.form()
    f = form.get("file")
    if f is None or not hasattr(f, "read"):
        raise DomainError("validation", "Attach a photo.")
    res = await store_image(f, user, "photo")
    return {"id": res["id"]}


@te_router.post("/chat")
async def chat(body: ChatIn, request: Request, user: dict = Depends(current_user)):
    r = rt()
    rate_limit(request, f"te:{user['id']}", 40, 600, per_ip=False)
    await require_access(r, user)
    if r.orchestrator is None:
        raise DomainError("llm_unavailable", "Tez isn't available right now. Please try again later.")
    photos = await load_photos(r, user["id"], body.photo_ids)
    res = await r.orchestrator.run_turn(customer(user), text=body.text, conversation_id=body.conversation_id,
                                        message_id=body.message_id, channel="text", customer_name=user.get("name"), photos=photos)
    return res.as_dict()


@te_router.get("/chat/latest")
async def chat_latest(user: dict = Depends(current_user)):
    return await rt().store.latest(customer(user)) or {"conversation_id": None, "transcript": []}


@te_router.get("/conversations")
async def conversations(user: dict = Depends(current_user)):
    return await rt().store.list(customer(user))


@te_router.get("/conversations/{cid}/transcript")
async def transcript(cid: str, user: dict = Depends(current_user)):
    return await rt().store.transcript(customer(user), cid)


@te_router.get("/requests")
async def my_requests(user: dict = Depends(current_user)):
    return await rt().requests.history(customer(user), home_id=None, category=None, query=None, limit=25)


@te_router.get("/requests/{rid}")
async def my_request(rid: str, user: dict = Depends(current_user)):
    return await rt().requests.get_status(customer(user), request_id=rid, query=None)


@te_router.get("/requests/{rid}/options")
async def my_request_options(rid: str, user: dict = Depends(current_user)):
    r = rt()
    return {"options": await r.market.for_customer_request(customer(user), rid) if r.market else []}


@te_router.post("/requests/{rid}/options/{oid}/shortlist")
async def shortlist_option(rid: str, oid: str, user: dict = Depends(current_user)):
    if not rt().market:
        raise HTTPException(404, "Web options are turned off. TezHelp works with its own onboarded vendors.")
    return await rt().market.shortlist(customer(user), rid, oid, None)


@te_router.post("/requests/{rid}/approve")
async def approve(rid: str, body: ApproveIn, user: dict = Depends(current_user)):
    """The only way a proposal is approved: an explicit, authenticated customer action. No agent tool can reach this."""
    return await rt().requests.customer_approve(customer(user), rid, proposal_id=body.proposal_id,
                                                confirmed_amount_inr=body.confirmed_amount_inr)


# ---- chat concierge: the customer's own decision on what Tez proposed
@te_router.get("/proposals")
async def open_proposals(user: dict = Depends(current_user)):
    return {"proposals": await _actions().open_for(customer(user))}


@te_router.get("/proposals/{pid}")
async def get_proposal(pid: str, user: dict = Depends(current_user)):
    return await _actions().get(customer(user), pid)


@te_router.post("/proposals/{pid}/approve")
async def approve_proposal(pid: str, request: Request, user: dict = Depends(current_user)):
    """Only an authenticated customer action reaches this. No agent tool can."""
    rate_limit(request, f"te-approve:{user['id']}", 20, 600, per_ip=False)
    return await _actions().approve(customer(user), pid)


@te_router.post("/proposals/{pid}/decline")
async def decline_proposal(pid: str, user: dict = Depends(current_user)):
    return await _actions().decline(customer(user), pid)


@te_router.post("/proposals/{pid}/cancel")
async def cancel_proposal(pid: str, user: dict = Depends(current_user)):
    """Withdraw a proposal and release any unpaid slot it was holding."""
    return await _actions().cancel(customer(user), pid)


def _actions():
    a = rt().actions
    if a is None:
        raise DomainError("actions_disabled", "Booking from chat is not available.")
    return a


@te_router.post("/requests/{rid}/cancel")
async def cancel(rid: str, body: CancelIn, user: dict = Depends(current_user)):
    return await rt().requests.customer_cancel(customer(user), rid, body.reason)


@te_router.post("/requests/{rid}/report-issue")
async def report_issue(rid: str, body: IssueIn, user: dict = Depends(current_user)):
    return await rt().requests.customer_report_issue(customer(user), rid, body.description)


# ---- voice
@te_router.post("/voice/sessions")
async def voice_start(body: VoiceStartIn, user: dict = Depends(current_user)):
    r = rt()
    await require_access(r, user)
    return await r.voice.start(customer(user), body.conversation_id, r.store)


@te_router.get("/voice/sessions/{sid}")
async def voice_get(sid: str, user: dict = Depends(current_user)):
    r = rt()
    return r.voice.view(await r.voice.get(customer(user), sid))


@te_router.post("/voice/sessions/{sid}/end")
async def voice_end(sid: str, user: dict = Depends(current_user)):
    return await rt().voice.end(customer(user), sid)


@te_router.post("/voice/llm/chat/completions")
async def voice_llm(request: Request, sid: str = Query(...), authorization: str | None = Header(None)):
    """Called by Agora, not by browsers. Runs the same orchestrator turn (same tools, guards, audit) for the session's customer."""
    r = rt()
    presented = (authorization or "")[7:].strip() if (authorization or "").lower().startswith("bearer ") else ""
    session = await r.voice.session_for_llm(sid, presented)
    body = await request.json()
    if body.get("stream") is False:
        return JSONResponse({"detail": "chat completions require streaming"}, status_code=400)
    messages = body.get("messages") or []
    text = last_user_text(messages)
    if not text:
        return StreamingResponse(sse_stream(""), media_type="text/event-stream")
    if r.orchestrator is None:
        return StreamingResponse(sse_stream("Sorry, I'm not available right now."), media_type="text/event-stream")
    user = await r.db.users.find_one({"id": session["customer_id"], "status": "active"}, {"_id": 0, "name": 1})
    if not user:
        raise DomainError("forbidden", "Invalid voice session.")
    pr = Principal(customer_id=session["customer_id"], role="customer")        # voice never elevates
    try:
        reply = (await r.orchestrator.run_turn(pr, text=text, conversation_id=session["conversation_id"],
                                               message_id=utterance_key(sid, messages, text), channel="voice",
                                               customer_name=user.get("name"))).reply
    except DomainError as e:
        reply = "Sorry, I'm having trouble right now. Could you try again?" if e.code in {"llm_unavailable", "busy"} else e.message
    return StreamingResponse(sse_stream(reply), media_type="text/event-stream")


# ================================================================== operations (TezHelp admins)
def ops(admin: dict) -> Principal:
    return Principal.from_user(admin)


@te_admin_router.get("/queue")
async def ops_queue(status: str | None = None, admin: dict = Depends(admin_user)):
    if status:
        try:
            Status(status)
        except ValueError:
            raise DomainError("validation", f"unknown status: {status}")
    return await rt().requests.ops_queue(ops(admin), status)


@te_admin_router.get("/requests/{rid}")
async def ops_request(rid: str, admin: dict = Depends(admin_user)):
    r = rt()
    doc = await r.requests._get(ops(admin), rid)
    view = r.requests.ops_view(doc)
    u = await r.db.users.find_one({"id": doc["customer_id"]}, {"_id": 0, "name": 1, "mobile": 1})
    h = await r.db.households.find_one({"id": doc["home_id"]}, {"_id": 0})
    return {**view, "customer": u, "home": h, "market_options": await r.market.for_request(rid) if r.market else []}


@te_admin_router.post("/requests/{rid}/transition")
async def ops_transition(rid: str, body: TransitionIn, admin: dict = Depends(admin_user)):
    return await rt().requests.ops_transition(ops(admin), rid, body.to, note=body.note,
                                              payment_reference=body.payment_reference, scheduled_for=body.scheduled_for)


@te_admin_router.post("/requests/{rid}/proposal")
async def ops_proposal(rid: str, body: ProposalIn, admin: dict = Depends(admin_user)):
    return await rt().requests.ops_set_proposal(ops(admin), rid, provider_name=body.provider_name, amount_inr=body.amount_inr,
                                                description=body.description, valid_until=body.valid_until,
                                                scheduled_for=body.scheduled_for)


@te_admin_router.post("/requests/{rid}/publish-proposal")
async def ops_publish(rid: str, admin: dict = Depends(admin_user)):
    return await rt().requests.ops_publish_proposal(ops(admin), rid)


@te_admin_router.post("/requests/{rid}/assign")
async def ops_assign(rid: str, body: AssignIn, admin: dict = Depends(admin_user)):
    return await rt().requests.ops_assign(ops(admin), rid, owner=body.owner, provider_name=body.provider_name,
                                          provider_id=body.provider_id)


@te_admin_router.post("/requests/{rid}/notes")
async def ops_note(rid: str, body: NoteIn, admin: dict = Depends(admin_user)):
    p = ops(admin)
    await rt().requests.add_note(p, rid, body.text, author=admin.get("name") or "operations", visibility=body.visibility)
    return rt().requests.ops_view(await rt().requests._get(p, rid))


@te_admin_router.get("/audit/{customer_id}")
async def ops_audit(customer_id: str, admin: dict = Depends(admin_user)):
    return await rt().audit.for_customer(customer_id)


class AutopilotIn(_Body):
    enabled: bool | None = None
    paused: bool | None = None
    preferred_days: list[int] | None = Field(None, max_length=7)
    preferred_window: str | None = None
    max_per_week: int | None = None


class MemoryIn(_Body):
    key: str = Field(min_length=2, max_length=50)
    value: str = Field(min_length=2, max_length=300)
    kind: Literal["preference", "access", "vendor", "appliance", "routine", "note"] = "preference"


@te_router.get("/autopilot")
async def my_autopilot(user: dict = Depends(current_user)):
    r = rt()
    if r.autopilot is None:
        return {"available": False}
    return {"available": True, "mandate": await r.autopilot.get(user["id"]), "activity": await r.autopilot.activity(user["id"]),
            "switched_off_by_admin": not await r.autopilot.switched_on()}


@te_router.put("/autopilot")
async def set_my_autopilot(body: AutopilotIn, user: dict = Depends(current_user)):
    r = rt()
    if r.autopilot is None:
        raise DomainError("autopilot_unavailable", "Autopilot is not available.")
    return {"mandate": await r.autopilot.set(user["id"], **body.model_dump())}


@te_router.get("/memory")
async def my_memory(user: dict = Depends(current_user)):
    return {"facts": await rt().memory.list(customer(user))}


@te_router.post("/memory")
async def add_memory(body: MemoryIn, user: dict = Depends(current_user)):
    return await rt().memory.remember(customer(user), key=body.key, value=body.value, kind=body.kind, source="customer")


@te_router.delete("/memory/{key}")
async def delete_memory(key: str, user: dict = Depends(current_user)):
    return await rt().memory.forget(customer(user), key)


@te_admin_router.get("/settings")
async def ops_settings(admin: dict = Depends(admin_user)):
    s = await te_settings_doc(rt())
    return {"te_members_only": bool(s.get("te_members_only")), "te_ops_sourced": s.get("te_ops_sourced") or [],
            "te_market_enabled": bool(s.get("te_market_enabled", False)), "te_autopilot_enabled": bool(s.get("te_autopilot_enabled", True)),
            "te_actions": await _actions().limits() if rt().actions else None}


@te_admin_router.put("/settings")
async def ops_settings_put(body: TeSettingsIn, admin: dict = Depends(admin_user)):
    r = rt()
    data = {k: v for k, v in body.model_dump().items() if v is not None}
    for o in data.get("te_ops_sourced", []):
        if not isinstance(o.get("name"), str) or not o["name"].strip() or len(o["name"]) > 80:
            raise DomainError("validation", "Each sourced category needs a name (max 80 characters).")
    if "te_actions" in data:
        from .booking import DEFAULT_LIMITS
        raw = data["te_actions"]
        clean = {}
        for k, dflt in DEFAULT_LIMITS.items():
            if k in raw:
                try:
                    clean[k] = bool(raw[k]) if isinstance(dflt, bool) else float(raw[k])
                except (TypeError, ValueError):
                    raise DomainError("validation", f"Invalid value for {k}.")
                if not isinstance(dflt, bool) and clean[k] < 0:
                    raise DomainError("validation", f"{k} cannot be negative.")
        data["te_actions"] = clean
    if data:
        await r.db.settings.update_one({"id": "global"}, {"$set": data}, upsert=True)
        await r.audit.record(customer_id=admin["id"], actor="operations", action="settings", outcome="ok",
                             input={"keys": sorted(data)}, actor_id=admin["id"])
    return await ops_settings(admin)


@te_admin_router.post("/reminders/deliver")
async def deliver_reminders(admin: dict = Depends(admin_user)):
    return {"sent": await rt().reminders.deliver_due()}


# ================================================================== mounting
def include_te(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain_error(_: Request, e: DomainError):
        return JSONResponse({"detail": e.message, "code": e.code}, status_code=STATUS_FOR_CODE.get(e.code, 400))

    app.include_router(te_router)
    app.include_router(te_admin_router)


async def te_startup(db) -> None:
    await ensure_indexes(db)


async def te_deliver_reminders() -> None:
    """Called from the app's existing reminder loop."""
    rt_ = get_runtime()
    await rt_.reminders.deliver_due()
    if rt_.autopilot is not None:
        await rt_.autopilot.run_once()            # routine visits for members who switched autopilot on; quote nudges
