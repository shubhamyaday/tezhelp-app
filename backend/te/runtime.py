"""Wiring: settings from the environment, and the object graph (services, tools, agent, voice).

`build_runtime(db, settings, ...)` takes everything as arguments so tests can pass a mock database and a scripted LLM.
`get_runtime()` builds the real one lazily from TezHelp's own `core` module (db, notify, availability, memberships).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from fastapi import HTTPException

from pymongo import ASCENDING, DESCENDING

from .agent.conversations import ConversationStore
from .agent.llm import AnthropicLLM
from .agent.orchestrator import Orchestrator
from .audit import AuditLog
from .common import DomainError
from .booking import BookingBridge, ChatActions
from .catalogue import ServiceCatalogue
from .homes import HomeContextService
from .autopilot import Autopilot
from .memory import MemoryService
from .market import AnthropicMarketSearcher, MarketService
from .ops import AppNotifier, QueueGateway, WebhookGateway
from .reminders import ReminderService
from .requests import RequestService
from .tools.definitions import build_registry
from .tools.registry import Services
from .voice.agora import AgoraConvoClient, AgoraRtcTokenProvider, VoiceError
from .voice.session import VoiceSessionManager


def _b(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class TeSettings:
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    model: str = field(default_factory=lambda: os.getenv("TE_MODEL", "claude-sonnet-5-5"))
    max_tokens: int = field(default_factory=lambda: int(os.getenv("TE_MAX_TOKENS", "1024")))
    max_tool_iterations: int = field(default_factory=lambda: int(os.getenv("TE_MAX_TOOL_ITERATIONS", "8")))
    ops_gateway: str = field(default_factory=lambda: os.getenv("TE_OPS_GATEWAY", "queue"))      # queue | webhook
    ops_webhook_url: str = field(default_factory=lambda: os.getenv("TE_OPS_WEBHOOK_URL", ""))
    ops_webhook_secret: str = field(default_factory=lambda: os.getenv("TE_OPS_WEBHOOK_SECRET", ""))
    market_enabled: bool = field(default_factory=lambda: _b("TE_MARKET_ENABLED", False))   # web search: off; Tez uses onboarded vendors only
    market_model: str = field(default_factory=lambda: os.getenv("TE_MARKET_MODEL", ""))
    market_max_searches: int = field(default_factory=lambda: int(os.getenv("TE_MARKET_MAX_SEARCHES", "4")))
    market_daily_limit: int = field(default_factory=lambda: int(os.getenv("TE_MARKET_DAILY_LIMIT", "10")))
    voice_enabled: bool = field(default_factory=lambda: _b("TE_VOICE_ENABLED"))
    agora_app_id: str = field(default_factory=lambda: os.getenv("AGORA_APP_ID", ""))
    agora_app_certificate: str = field(default_factory=lambda: os.getenv("AGORA_APP_CERTIFICATE", ""))
    agora_customer_id: str = field(default_factory=lambda: os.getenv("AGORA_CUSTOMER_ID", ""))
    agora_customer_secret: str = field(default_factory=lambda: os.getenv("AGORA_CUSTOMER_SECRET", ""))
    agora_rest_base: str = field(default_factory=lambda: os.getenv(
        "AGORA_REST_BASE", "https://api.agora.io/api/conversational-ai-agent/v2/projects"))
    agora_asr_json: str = field(default_factory=lambda: os.getenv("AGORA_ASR_JSON", ""))
    agora_tts_json: str = field(default_factory=lambda: os.getenv("AGORA_TTS_JSON", ""))
    public_base_url: str = field(default_factory=lambda: os.getenv("TE_PUBLIC_BASE_URL", ""))
    voice_llm_secret: str = field(default_factory=lambda: os.getenv("TE_VOICE_LLM_SECRET", ""))


@dataclass
class Runtime:
    settings: TeSettings
    db: object
    audit: AuditLog
    homes: HomeContextService
    catalogue: ServiceCatalogue
    requests: RequestService
    reminders: ReminderService
    store: ConversationStore
    registry: object
    orchestrator: Orchestrator | None
    voice: VoiceSessionManager
    notifier: AppNotifier
    market: object = None
    actions: object = None
    memory: object = None
    autopilot: object = None


def _usage_sink(db):
    """Feeds each Claude call's token counts into TezHelp's agent cost tracker (Overview > Agent credits). Never raises."""
    async def sink(feature: str, usage: dict | None, user_id: str | None, ok: bool = True) -> None:
        if not usage:
            return
        try:
            try:
                from backend import agent_cost
            except ModuleNotFoundError:
                import agent_cost
            await agent_cost.record(feature, usage.get("model", ""), usage.get("input_tokens", 0), usage.get("output_tokens", 0), user_id, ok,
                                    cache_write=usage.get("cache_write_tokens", 0), cache_read=usage.get("cache_read_tokens", 0), database=db)
        except Exception:  # noqa: BLE001
            pass
    return sink


def build_runtime(db, settings: TeSettings, *, notify_fn, availability_fn=None, membership_fn=None, today_fn=None,
                  llm=None, gateway=None, convo=None, rtc=None, searcher=None, bridge: BookingBridge | None = None,
                  vendors_fn=None, dispatch_fn=None, vendor_bridge=None) -> Runtime:
    sink = _usage_sink(db)
    if searcher is None and settings.anthropic_api_key and settings.market_enabled:
        searcher = AnthropicMarketSearcher(settings.anthropic_api_key, settings.market_model or settings.model,
                                           max_searches=settings.market_max_searches, usage_sink=sink)
    audit = AuditLog(db)
    push_ok = os.getenv("EMERGENT_PUSH_KEY", "placeholder") not in ("", "placeholder")
    notifier = AppNotifier(notify_fn, push_configured=push_ok)
    homes = HomeContextService(db, membership_fn=membership_fn, today_fn=today_fn)
    catalogue = ServiceCatalogue(db, availability_fn, vendors_fn)
    if gateway is None:
        gateway = (WebhookGateway(settings.ops_webhook_url, settings.ops_webhook_secret)
                   if settings.ops_gateway == "webhook" else QueueGateway(db, notifier))
    requests = RequestService(db, homes, catalogue, gateway, notifier, audit)
    requests.vendor_dispatch = dispatch_fn
    reminders = ReminderService(db, homes, notifier)
    market = None if searcher is None else MarketService(db, homes, requests, searcher, enabled_fn=lambda: _market_enabled(db, settings),
                           daily_limit=settings.market_daily_limit)
    actions = ChatActions(db, bridge, audit, notifier) if bridge is not None else None
    memory = MemoryService(db)
    autopilot = Autopilot(db, bridge, availability_fn, audit, notifier) if bridge is not None else None
    registry = build_registry(Services(homes=homes, catalogue=catalogue, requests=requests, reminders=reminders, audit=audit, market=market, actions=actions, vendor=vendor_bridge,
                                       memory=memory, autopilot=autopilot))
    store = ConversationStore(db)
    if llm is None and settings.anthropic_api_key:
        llm = AnthropicLLM(settings.anthropic_api_key, settings.model, settings.max_tokens)
    orchestrator = Orchestrator(llm=llm, registry=registry, store=store, homes=homes, audit=audit,
                                max_iterations=settings.max_tool_iterations, usage_sink=sink, memory=memory) if llm else None
    if convo is None and settings.voice_enabled:
        try:
            convo = AgoraConvoClient(settings)
            rtc = rtc or AgoraRtcTokenProvider(settings.agora_app_id, settings.agora_app_certificate)
        except VoiceError:
            convo = None            # voice stays unavailable; text is unaffected
    voice = VoiceSessionManager(db=db, settings=settings, convo=convo, tokens=rtc, audit=audit)
    return Runtime(settings, db, audit, homes, catalogue, requests, reminders, store, registry, orchestrator, voice, notifier, market, actions, memory, autopilot)


async def _market_enabled(db, settings) -> bool:
    row = await db.settings.find_one({"id": "global"}, {"te_market_enabled": 1}) or {}
    return bool(row.get("te_market_enabled", True))


async def ensure_indexes(db) -> None:
    await db.te_market_options.create_index([("customer_id", ASCENDING), ("request_id", ASCENDING)])
    await db.te_market_searches.create_index([("customer_id", ASCENDING), ("at", DESCENDING)])
    await db.te_requests.create_index([("customer_id", ASCENDING), ("created_at", DESCENDING)])
    await db.te_requests.create_index([("customer_id", ASCENDING), ("home_id", ASCENDING)])
    await db.te_requests.create_index([("customer_id", ASCENDING), ("idempotency_key", ASCENDING)], unique=True,
                                      partialFilterExpression={"idempotency_key": {"$type": "string"}})
    await db.te_memory.create_index([("customer_id", ASCENDING), ("key", ASCENDING)], unique=True)
    await db.te_mandates.create_index([("customer_id", ASCENDING)], unique=True)
    await db.te_autopilot_log.create_index([("customer_id", ASCENDING), ("at", DESCENDING)])
    await db.te_reminders.create_index([("customer_id", ASCENDING), ("due_date", ASCENDING)])
    await db.te_reminders.create_index([("customer_id", ASCENDING), ("idempotency_key", ASCENDING)], unique=True,
                                       partialFilterExpression={"idempotency_key": {"$type": "string"}})
    await db.te_proposals.create_index([("customer_id", ASCENDING), ("created_at", DESCENDING)])
    await db.te_proposals.create_index([("customer_id", ASCENDING), ("status", ASCENDING)])
    await db.te_conversations.create_index([("customer_id", ASCENDING), ("updated_at", DESCENDING)])
    await db.te_ops_queue.create_index([("status", ASCENDING), ("created_at", ASCENDING)])
    await db.te_voice_sessions.create_index([("customer_id", ASCENDING), ("started_at", DESCENDING)])
    await db.audit_logs.create_index([("action", ASCENDING), ("details.customer_id", ASCENDING), ("created_at", DESCENDING)])


_runtime: Runtime | None = None


def get_runtime() -> Runtime:
    """The real runtime, built once from TezHelp's own modules."""
    global _runtime
    if _runtime is None:
        try:
            from backend import core
        except ModuleNotFoundError:
            import core

        async def membership(user_id: str):
            m = await core.active_membership(user_id)
            if not m:
                return None
            v = await core.membership_view(m)
            return {k: v.get(k) for k in ("plan_name", "status", "visits_remaining", "visits_total", "end_date", "days_left")}

        vf, df, vb = _vendor_wiring(core)
        _runtime = build_runtime(core.db, TeSettings(), notify_fn=core.notify, availability_fn=core.availability,
                                 membership_fn=membership, today_fn=lambda: core.today_ist().isoformat(), bridge=_real_bridge(core),
                                 vendors_fn=vf, dispatch_fn=df, vendor_bridge=vb)
    return _runtime


@dataclass
class VendorBridge:
    quotes: object          # async (customer_id, request_id) -> dict
    propose_time: object    # async (customer_id, lead_id, date, time) -> dict
    slots: object = None    # async (customer_id, lead_id) -> dict   open visit slots from the vendor's calendar
    message: object = None  # async (customer_id, lead_id, text) -> dict   Tez writes to the vendor
    problem: object = None  # async (customer_id, step, lead_id, **kw) -> dict   24-hour warranty triage


def _vendor_wiring(core):
    """Onboarded, verified vendors are the only non-in-house offer. Tez asks them for quotes itself and follows the job through."""
    def mods():
        try:
            from backend import vendors as V, vendor_agent as A, vendor_ops as VO, vendor_calendar as VC, vendor_chat as VM
        except ModuleNotFoundError:
            import vendors as V, vendor_agent as A, vendor_ops as VO, vendor_calendar as VC, vendor_chat as VM
        VC.db = VM.db = core.db
        mods.extra = (VC, VM)
        return V, A, VO

    mods.extra = None

    async def offered():
        V, _, _ = mods()
        seen: dict = {}
        async for u in core.db.users.find({"role": "partner", "status": "active", "partner.type": "vendor"}, {"_id": 0, "partner": 1}):
            if not V._is_verified(u):
                continue
            for c in (u["partner"].get("categories") or []):
                seen.setdefault(c, c.replace("_", " ").title())
        return [{"category": c, "name": n} for c, n in seen.items()]

    async def dispatch(rid):
        V, A, _ = mods()
        r = await core.db.te_requests.find_one({"_id": rid})
        if not r:
            return 0
        cands = await A.eligible_vendors(r, set())
        pick = [c["id"] for c in cands[:A.TARGET_VENDORS]]
        if not pick:
            return 0
        sent = await V.create_leads(rid, pick, "agent", "Tez")
        return len(sent)

    async def quotes(cid, rid):
        V, _, _ = mods()
        user = await core.db.users.find_one({"id": cid}, {"_id": 0})
        data = await V.my_quotes(rid, user)
        slim = lambda c: {k: c.get(k) for k in ("lead_id", "vendor_name", "price_inr", "scope_included", "scope_excluded", "available_from", "valid_until", "expired", "tags", "stats")}
        job = data.get("job")
        _, _, _ = mods()
        VM = mods.extra[1]
        leads = [c["lead_id"] for c in data["quotes"]] + ([job["lead_id"]] if job else [])
        msgs = {lid: (await VM.thread(lid, 8)) for lid in leads}
        return {"vendor_messages": {k: v for k, v in msgs.items() if v}, "quotes": [slim(c) for c in data["quotes"]], "recommended_lead_id": data["recommended"], "why": data["reasons"], "still_waiting_on_vendors": data["waiting"],
                "job": ({k: job.get(k) for k in ("lead_id", "status", "vendor_name", "price_inr", "paid", "schedule", "proposal", "progress", "done_at", "can_confirm")} if job else None),
                "how_to_book": "The customer reviews and pays the quote they pick in the app (Quotes on the request). Tez cannot pay."}

    async def propose_time(cid, lid, d, t):
        V, _, VO = mods()
        user = await core.db.users.find_one({"id": cid}, {"_id": 0})
        lead = await V._my_job(lid, user)
        s = await VO.propose(lead, VO.SlotIn(date=d, time=t), "customer")
        return {"proposed": True, "visit": s, "note": "Sent to the vendor; the visit is fixed once they accept."}

    async def slots(cid, lid):
        V, _, _ = mods()
        VC = mods.extra[0]
        user = await core.db.users.find_one({"id": cid}, {"_id": 0})
        lead = await V._my_job(lid, user)
        s = await VC.open_slots(lead["vendor_id"], 10, exclude_lead=lid)
        return {"restricted": s is not None, "open_days": s if s is not None else [], "note": "restricted=false means the provider has not published hours; any reasonable time can be proposed."}

    async def message(cid, lid, text):
        V, _, _ = mods()
        VM = mods.extra[1]
        user = await core.db.users.find_one({"id": cid}, {"_id": 0})
        lead = await core.db.vendor_leads.find_one({"id": lid})
        if not lead:
            raise HTTPException(404, "Not found")
        await V._my_request(lead["request_id"], user)
        return {"sent": await VM.post(lead, "tez", text, "Tez")}

    async def problem(cid, step, lid, **kw):
        try:
            from backend import warranty as W
        except ModuleNotFoundError:
            import warranty as W
        W.db = core.db
        user = await core.db.users.find_one({"id": cid}, {"_id": 0})
        try:
            if step == "options":
                return await W.info(lid, user)
            if step == "start":
                return await W.start(lid, W.StartIn(issue=kw["issue"], details=kw.get("details") or ""), user)
            return await W.answer(lid, W.AnswerIn(fixed=bool(kw["fixed"]), details=kw.get("details") or ""), user)
        except HTTPException as e:
            raise DomainError("not_allowed", e.detail if isinstance(e.detail, str) else "That can't be done right now.") from e

    return offered, dispatch, VendorBridge(quotes, propose_time, slots, message, problem)


def _real_bridge(core) -> BookingBridge:
    """Connects chat actions to TezHelp's own booking and plan code, so there is one set of rules."""
    def srv():
        try:
            from backend import server
        except ModuleNotFoundError:
            import server
        return server

    def hp():
        try:
            from backend import home_plan
        except ModuleNotFoundError:
            import home_plan
        return home_plan

    async def user(uid):
        u = await core.db.users.find_one({"id": uid}, {"_id": 0})
        if not u:
            raise LookupError("user")
        return u

    async def quote(uid, body):
        s = srv()
        return await s.build_quote(await user(uid), s.QuoteIn(**body))

    async def create(uid, body):
        s = srv()
        return await s.create_booking(s.BookingIn(**body), await user(uid))

    async def slot_free(service_id, d, slot):
        svc = await core.db.services.find_one({"id": service_id, "active": True}, {"_id": 0})
        return bool(svc) and await srv().slot_is_free(svc, d, slot)

    async def overview(uid):
        return await hp().overview(uid)

    async def plan_quote(uid, items, when):
        h = hp()
        m = await core.active_membership(uid)
        if not m or m["status"] != "active":
            raise h.HTTPException(409, "The customer has no active membership")
        return await h.quote_adjustment(m, [h.AdjItem(**i) for i in items], when)

    async def plan_apply(uid, items, when, idem):
        h = hp()
        return await h.save_adjustment(await user(uid), h.AdjustIn(items=[h.AdjItem(**i) for i in items], when=when, idempotency_key=idem))

    async def release(uid, booking_id):
        b = await core.db.bookings.find_one({"id": booking_id, "user_id": uid}, {"_id": 0, "status": 1})
        if not b:
            return False
        if b.get("status") in ("expired", "cancelled"):     # the hold already timed out or was cancelled: nothing is held any more
            return True
        if b.get("status") != "pending_payment":             # paid or under way: normal cancellation rules apply, not this card
            return False
        await srv().cancel_booking(booking_id, await user(uid))
        return True

    from . import self_service as SS

    async def change_preview(uid, op, args):
        return await SS.preview(core, srv(), uid, op, args)

    async def change_apply(uid, op, args):
        return await SS.apply(core, srv(), uid, op, args)

    return BookingBridge(quote, create, slot_free, overview, plan_quote, plan_apply, release, change_preview, change_apply)


def set_runtime(rt: Runtime | None) -> None:
    global _runtime
    _runtime = rt
