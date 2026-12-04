"""The agent tools: schemas, descriptions and thin handlers over the domain services."""
from __future__ import annotations

import hashlib
import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..common import DomainError
from ..homes import TOPICS
from ..requests import ESCALATION_REASONS, URGENCY
from .registry import Tool, ToolContext, ToolRegistry, Services


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Urgency = Literal[tuple(URGENCY)]  # type: ignore[valid-type]
Topic = Literal[tuple(TOPICS)]  # type: ignore[valid-type]
Escalation = Literal[tuple(ESCALATION_REASONS)]  # type: ignore[valid-type]
RequestId = Field(pattern=r"^REQ-[A-Z0-9]{8}$", description="Request ID such as REQ-7K3M9QX2, exactly as returned by a tool")


def _key(ctx: ToolContext, *parts: str) -> str:
    raw = "|".join([ctx.principal.customer_id, ctx.conversation_id or "-", *[re.sub(r"\s+", " ", p.lower()).strip() for p in parts]])
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


# ------------------------------------------------------------------ get_home_context
class GetHomeContextIn(_In):
    home_id: str | None = Field(None, description="Home ID. Omit if the customer has only one home.")
    topics: list[Topic] = Field(default_factory=lambda: ["profile", "address", "rooms", "appliances"],
                                description="Only the topics relevant to the conversation. bookings = upcoming bookings; service_history = completed visits; membership = plan and visits left.", max_length=11)
    focus: str | None = Field(None, max_length=80, description="Optional keyword to filter appliances/history/instructions, e.g. 'bathroom' or 'washing machine'.")


async def get_home_context(ctx: ToolContext, a: GetHomeContextIn) -> dict:
    return await ctx.services.homes.get_context(ctx.principal, home_id=a.home_id, topics=list(a.topics), focus=a.focus)


# ------------------------------------------------------------------ create_request
class CreateRequestIn(_In):
    home_id: str | None = Field(None, description="Omit if the customer has only one home.")
    category: str = Field(description="Lowercase slug: use the catalogue entry's category when one matches (e.g. 'bathroom'). If nothing is listed, use a short descriptive slug such as 'geyser_repair' or 'curtain_care'.")
    subcategory: str | None = Field(None, max_length=60, description="e.g. 'washing_machine', 'bathroom_deep_clean'")
    description: str = Field(min_length=5, max_length=1000, description="What the customer needs, using only facts they gave you or that tools returned. Convert relative dates ('this Saturday') into the actual date.")
    urgency: Urgency = Field("normal", description="'urgent' only for safety or active damage (flooding, gas smell, electrical sparks).")
    preferred_time: str | None = Field(None, max_length=120, description="The customer's stated preferred time, e.g. 'Saturday 5 Dec 2026, morning'. It is a preference, not a booking.")


async def create_request(ctx: ToolContext, a: CreateRequestIn) -> dict:
    return await ctx.services.requests.create(
        ctx.principal, home_id=a.home_id, original_message=ctx.last_user_message, category=a.category,
        subcategory=a.subcategory, description=a.description, urgency=a.urgency, preferred_time=a.preferred_time,
        conversation_id=ctx.conversation_id,
        idempotency_key=_key(ctx, a.category, a.subcategory or "", a.description, a.home_id or ""))


# ------------------------------------------------------------------ update_request_details
class UpdateRequestDetailsIn(_In):
    request_id: str = RequestId
    description: str | None = Field(None, min_length=5, max_length=1000)
    urgency: Urgency | None = None
    preferred_time: str | None = Field(None, max_length=120)
    subcategory: str | None = Field(None, max_length=60)


async def update_request_details(ctx: ToolContext, a: UpdateRequestDetailsIn) -> dict:
    return await ctx.services.requests.update_details(
        ctx.principal, a.request_id, description=a.description, urgency=a.urgency,
        preferred_time=a.preferred_time, subcategory=a.subcategory)


# ------------------------------------------------------------------ get_request_status
class GetRequestStatusIn(_In):
    request_id: str | None = Field(None, pattern=r"^REQ-[A-Z0-9]{8}$")
    query: str | None = Field(None, max_length=80, description="Keywords describing the request when the ID is unknown, e.g. 'repair' or 'geyser'.")


async def get_request_status(ctx: ToolContext, a: GetRequestStatusIn) -> dict:
    return await ctx.services.requests.get_status(ctx.principal, request_id=a.request_id, query=a.query)


# ------------------------------------------------------------------ get_request_history
class GetRequestHistoryIn(_In):
    home_id: str | None = None
    category: str | None = Field(None, max_length=40)
    query: str | None = Field(None, max_length=80, description="Keywords, e.g. 'bathroom deep clean'.")
    limit: int = Field(10, ge=1, le=25)


async def get_request_history(ctx: ToolContext, a: GetRequestHistoryIn) -> dict:
    s = ctx.services
    out: dict = {"requests": await s.requests.history(ctx.principal, home_id=a.home_id, category=a.category,
                                                      query=a.query, limit=a.limit)}
    try:
        h = await s.homes.get_context(ctx.principal, home_id=a.home_id, topics=["service_history", "bookings"], focus=a.query or a.category)
        out["home_id"] = h["home_id"]
        out["past_services_on_file"] = h.get("service_history", [])
        out["upcoming_bookings"] = h.get("bookings", [])
    except DomainError as e:
        out["past_services_on_file"] = []
        out["home_note"] = e.message
    if not out["requests"] and not out["past_services_on_file"] and not out.get("upcoming_bookings"):
        out["note"] = "Nothing on record matches. Do not guess; tell the customer there is no record."
    return out


# ------------------------------------------------------------------ get_service_catalogue
class GetServiceCatalogueIn(_In):
    query: str | None = Field(None, max_length=80, description="Keywords for the service the customer wants. Omit to list everything.")
    on_date: date | None = Field(None, description="ISO date (YYYY-MM-DD). When set, bookable matches include the open slots that day. Convert 'this Saturday' using today's date.")


async def get_service_catalogue(ctx: ToolContext, a: GetServiceCatalogueIn) -> dict:
    cat = ctx.services.catalogue
    services = await cat.list(a.query)
    for s in services:
        if s["status"] == "bookable_in_app":
            s["availability"] = await cat.open_slots(s["key"], a.on_date.isoformat() if a.on_date else None)
    note = ("Only what is listed here is a known TezHelp service. 'bookable_in_app': the customer books and pays in the app "
            "(book_link); Tez cannot book it, but may create a request if they want the team to arrange it. 'coming_soon': not "
            "bookable yet. 'ops_fulfilled': the team arranges it by hand. Quote prices exactly as price_note says; a missing "
            "price means unknown. Availability is live from the booking engine, but a slot is only held when the customer books it.")
    if not services:
        note = ("No listed service matches. Treat it as not currently offered: say so honestly and offer to send an "
                "exploratory request to the TezHelp team.")
    return {"services": services, "note": note}


# ------------------------------------------------------------------ add_request_note
class AddRequestNoteIn(_In):
    request_id: str = RequestId
    note: str = Field(min_length=1, max_length=1000, description="A fact from the customer worth passing to the team (access instructions, extra detail).")


async def add_request_note(ctx: ToolContext, a: AddRequestNoteIn) -> dict:
    return await ctx.services.requests.add_note(ctx.principal, a.request_id, a.note, author="te", visibility="shared")


# ------------------------------------------------------------------ escalate_to_operations
class EscalateIn(_In):
    request_id: str = RequestId
    requires: Escalation = Field(description="Why a human is needed.")
    summary: str = Field(min_length=5, max_length=800, description="One short paragraph for the operations team: what the customer wants and what is needed.")


async def escalate_to_operations(ctx: ToolContext, a: EscalateIn) -> dict:
    return await ctx.services.requests.escalate(ctx.principal, a.request_id, requires=a.requires, summary=a.summary)


# ------------------------------------------------------------------ market options (web discovery)
class FindMarketOptionsIn(_In):
    service: str = Field(min_length=3, max_length=80, description="The service needed, e.g. 'deep cleaning' or 'AC repair'.")
    request_id: str | None = Field(None, pattern=r"^REQ-[A-Z0-9]{8}$", description="Attach the options to this request if one exists.")
    home_id: str | None = None


async def find_market_options(ctx: ToolContext, a: FindMarketOptionsIn) -> dict:
    if ctx.services.market is None:
        raise DomainError("market_unavailable", "Web search for options is not available.")
    return await ctx.services.market.find(ctx.principal, home_id=a.home_id, service=a.service, request_id=a.request_id)


class ShortlistIn(_In):
    request_id: str = RequestId
    option_id: str = Field(pattern=r"^OPT-[A-Z0-9]{8}$", description="option_id exactly as returned by find_market_options")
    customer_note: str | None = Field(None, max_length=300)


async def shortlist_market_option(ctx: ToolContext, a: ShortlistIn) -> dict:
    if ctx.services.market is None:
        raise DomainError("market_unavailable", "Not available.")
    return await ctx.services.market.shortlist(ctx.principal, a.request_id, a.option_id, a.customer_note)


# ------------------------------------------------------------------ onboarded vendors: quotes and visit time
class GetVendorQuotesIn(_In):
    request_id: str = RequestId


async def get_vendor_quotes(ctx: ToolContext, a: GetVendorQuotesIn) -> dict:
    if ctx.services.vendor is None:
        raise DomainError("vendors_unavailable", "Vendor quotes are not available.")
    return await ctx.services.vendor.quotes(ctx.principal.customer_id, a.request_id)


class ProposeVisitTimeIn(_In):
    lead_id: str = Field(min_length=4, max_length=60, description="job.lead_id from get_vendor_quotes, for a paid and booked job only.")
    visit_date: date = Field(description="ISO date the customer wants the visit, at least an hour from now, within 30 days.")
    time: str = Field(pattern=r"^\d{2}:\d{2}$", description="24h HH:MM start time the customer asked for.")


async def propose_visit_time(ctx: ToolContext, a: ProposeVisitTimeIn) -> dict:
    if ctx.services.vendor is None:
        raise DomainError("vendors_unavailable", "Scheduling is not available.")
    return await ctx.services.vendor.propose_time(ctx.principal.customer_id, a.lead_id, a.visit_date.isoformat(), a.time)


class GetVendorSlotsIn(_In):
    lead_id: str = Field(min_length=4, max_length=60, description="job.lead_id from get_vendor_quotes (a booked job).")


async def get_vendor_slots(ctx: ToolContext, a: GetVendorSlotsIn) -> dict:
    if ctx.services.vendor is None:
        raise DomainError("vendors_unavailable", "Scheduling is not available.")
    return await ctx.services.vendor.slots(ctx.principal.customer_id, a.lead_id)


class MessageVendorIn(_In):
    lead_id: str = Field(min_length=4, max_length=60, description="lead_id of a quote or booked job from get_vendor_quotes.")
    text: str = Field(min_length=2, max_length=500, description="What to tell the vendor, in plain words. No phone numbers or e-mail addresses.")


async def message_vendor(ctx: ToolContext, a: MessageVendorIn) -> dict:
    if ctx.services.vendor is None:
        raise DomainError("vendors_unavailable", "Messaging is not available.")
    return await ctx.services.vendor.message(ctx.principal.customer_id, a.lead_id, a.text)


# ------------------------------------------------------------------ problems with finished vendor work (24-hour warranty)
class ReportProblemIn(_In):
    lead_id: str = Field(min_length=4, max_length=60, description="job.lead_id from get_vendor_quotes for a finished job.")
    issue: str | None = Field(None, max_length=30, description="An issue code from the options returned by a first call without it. Omit to get the options.")
    details: str = Field("", max_length=400, description="What the customer said is wrong, in their words.")


async def report_job_problem(ctx: ToolContext, a: ReportProblemIn) -> dict:
    if ctx.services.vendor is None or ctx.services.vendor.problem is None:
        raise DomainError("vendors_unavailable", "Reporting a problem is not available.")
    return await ctx.services.vendor.problem(ctx.principal.customer_id, "options" if not a.issue else "start", a.lead_id, issue=a.issue, details=a.details)


class AnswerProblemIn(_In):
    lead_id: str = Field(min_length=4, max_length=60)
    fixed: bool = Field(description="True only if the customer says the tips fixed it.")
    details: str = Field("", max_length=400)


async def answer_job_problem(ctx: ToolContext, a: AnswerProblemIn) -> dict:
    if ctx.services.vendor is None or ctx.services.vendor.problem is None:
        raise DomainError("vendors_unavailable", "Reporting a problem is not available.")
    return await ctx.services.vendor.problem(ctx.principal.customer_id, "answer", a.lead_id, fixed=a.fixed, details=a.details)


# ------------------------------------------------------------------ memory and autopilot
class RememberIn(_In):
    key: str = Field(min_length=2, max_length=50, description="Short label, e.g. 'preferred visit time', 'gate access', 'liked vendor ac'.")
    value: str = Field(min_length=2, max_length=300, description="The fact in plain words, exactly as the customer said or confirmed it.")
    kind: Literal["preference", "access", "vendor", "appliance", "routine", "note"] = "preference"
    home_id: str | None = None


async def remember_fact(ctx: ToolContext, a: RememberIn) -> dict:
    if ctx.services.memory is None:
        raise DomainError("memory_unavailable", "Memory is not available.")
    return await ctx.services.memory.remember(ctx.principal, key=a.key, value=a.value, kind=a.kind, source="tez", home_id=a.home_id)


class ForgetIn(_In):
    key: str = Field(min_length=2, max_length=50, description="The label of the remembered fact, as shown in the remembered list.")


async def forget_fact(ctx: ToolContext, a: ForgetIn) -> dict:
    if ctx.services.memory is None:
        raise DomainError("memory_unavailable", "Memory is not available.")
    return await ctx.services.memory.forget(ctx.principal, a.key)


class AutopilotStatusIn(_In):
    pass


async def get_autopilot_status(ctx: ToolContext, a: AutopilotStatusIn) -> dict:
    if ctx.services.autopilot is None:
        raise DomainError("autopilot_unavailable", "Autopilot is not available.")
    ap = ctx.services.autopilot
    cid = ctx.principal.customer_id
    return {"mandate": await ap.get(cid), "recent_activity": await ap.activity(cid, 8),
            "note": "Only the customer can turn autopilot on, pause it or change it, in the app under Autopilot. You cannot. Autopilot only books visits already covered by the plan."}


# ------------------------------------------------------------------ create_care_reminder
class CreateCareReminderIn(_In):
    home_id: str | None = None
    title: str = Field(min_length=3, max_length=120, description="e.g. 'Get the AC serviced'")
    due_date: date = Field(description="ISO date (YYYY-MM-DD), today or later. Ask the customer if they gave no date.")
    recurrence: Literal["none", "monthly", "quarterly", "half_yearly", "yearly"] = "none"
    notes: str | None = Field(None, max_length=500)


async def create_care_reminder(ctx: ToolContext, a: CreateCareReminderIn) -> dict:
    return await ctx.services.reminders.create(
        ctx.principal, home_id=a.home_id, title=a.title, due_date=a.due_date, recurrence=a.recurrence,
        notes=a.notes, appliance_id=None,
        idempotency_key=_key(ctx, a.title, a.due_date.isoformat(), a.home_id or ""))


# ------------------------------------------------------------------ concierge: propose, never execute
class GetMyBookingsIn(_In):
    pass


async def get_my_bookings(ctx: ToolContext, a: GetMyBookingsIn) -> dict:
    return await _actions(ctx).my_bookings(ctx.principal)


class GetMembershipOverviewIn(_In):
    pass


async def get_membership_overview(ctx: ToolContext, a: GetMembershipOverviewIn) -> dict:
    return await _actions(ctx).overview(ctx.principal)


class ProposeBookingIn(_In):
    home_id: str | None = Field(None, description="Omit if the customer has only one home.")
    service_id: str = Field(min_length=3, max_length=80, description="The `key` of a bookable_in_app service from get_service_catalogue, exactly as returned.")
    units: int = Field(1, ge=1, le=50, description="Number of units (e.g. bathrooms). Take it from what the customer said or the home profile; ask if unknown.")
    booking_date: date = Field(description="ISO date (YYYY-MM-DD) of an open slot returned by get_service_catalogue with on_date.")
    slot: str = Field(min_length=3, max_length=20, description="A slot time exactly as returned by get_service_catalogue for that date.")
    notes: str | None = Field(None, max_length=300, description="Access instructions or details the customer gave.")


async def propose_booking(ctx: ToolContext, a: ProposeBookingIn) -> dict:
    return await _actions(ctx).propose_booking(ctx.principal, home_id=a.home_id, homes=ctx.services.homes, service_id=a.service_id, units=a.units,
                                               date=a.booking_date.isoformat(), slot=a.slot, notes=a.notes or "")


class PlanItemIn(_In):
    service_id: str = Field(min_length=3, max_length=80, description="Service id from get_membership_overview.services")
    units: int = Field(ge=1, le=20, description="Target units per visit, e.g. 3 bathrooms")
    frequency: str = Field(min_length=3, max_length=20, description="A frequency key from get_membership_overview.frequencies, e.g. 'weekly'")


class QuotePlanChangeIn(_In):
    items: list[PlanItemIn] = Field(min_length=1, max_length=6)
    when: Literal["renewal", "now"] = "renewal"


async def quote_plan_change(ctx: ToolContext, a: QuotePlanChangeIn) -> dict:
    return {"quote": await ctx.services.actions._b.plan_quote(ctx.principal.customer_id, [i.model_dump() for i in a.items], a.when)}


async def propose_plan_change(ctx: ToolContext, a: QuotePlanChangeIn) -> dict:
    return await _actions(ctx).propose_plan_change(ctx.principal, items=[i.model_dump() for i in a.items], when=a.when)


class ProposeChangeIn(_In):
    op: Literal["update_address", "update_home_details", "update_profile", "reschedule_booking", "cancel_booking", "update_booking_notes"]
    home_id: str | None = Field(None, description="Which home, if the account has more than one.")
    flat: str | None = Field(None, max_length=60)
    society: str | None = Field(None, max_length=120)
    address: str | None = Field(None, max_length=240)
    locality: str | None = Field(None, max_length=120)
    city: str | None = Field(None, max_length=60)
    pincode: str | None = Field(None, max_length=10)
    home_name: str | None = Field(None, max_length=60, description="update_home_details: a nickname for the home.")
    access_instructions: str | None = Field(None, max_length=400, description="update_home_details: gate, guard, lift, parking, pets.")
    preferences: str | None = Field(None, max_length=400, description="update_home_details: general preferences for visits.")
    name: str | None = Field(None, max_length=80, description="update_profile: the customer's own name.")
    booking_id: str | None = Field(None, max_length=80, description="The `id` (or code) from get_my_bookings.")
    booking_date: date | None = Field(None, description="reschedule_booking: the new date, an open slot from get_service_catalogue with on_date.")
    slot: str | None = Field(None, max_length=20, description="reschedule_booking: the new slot exactly as returned.")
    notes: str | None = Field(None, max_length=400, description="update_booking_notes: what the partner should know.")


async def propose_change(ctx: ToolContext, a: ProposeChangeIn) -> dict:
    args = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in a.model_dump().items() if k != "op" and v is not None}
    return await _actions(ctx).propose_change(ctx.principal, op=a.op, args=args)


class GetUpgradeOptionsIn(_In):
    pass


async def get_upgrade_options(ctx: ToolContext, a: GetUpgradeOptionsIn) -> dict:
    return await _actions(ctx).upgrade_options(ctx.principal)


def _actions(ctx: ToolContext):
    if ctx.services.actions is None:
        raise DomainError("actions_unavailable", "Booking and plan changes from chat are not available.")
    return ctx.services.actions


def build_registry(services: Services) -> ToolRegistry:
    reg = ToolRegistry(services)
    for name, desc, model, fn, writes in [
        ("get_home_context",
         "Read what TezHelp has on file about the customer's home. Request only the topics you need. "
         "The result lists `not_on_file` items: never fill those gaps from imagination.",
         GetHomeContextIn, get_home_context, False),
        ("create_request",
         "Create a real, persisted household request and hand it to the TezHelp operations team (real people, working manually). "
         "Call it only when you know what the customer needs. It does NOT book anything, find a provider or set a price. "
         "Tell the customer a request exists only if this returns ok with created=true (or duplicate=true).",
         CreateRequestIn, create_request, True),
        ("update_request_details",
         "Change description, urgency, preferred time or subcategory of an existing request that has not reached the proposal stage.",
         UpdateRequestDetailsIn, update_request_details, True),
        ("get_request_status",
         "Get the real current status, timeline, notes and (once presented) proposal of a request. "
         "Use request_id if known, otherwise query keywords. Never state a status from memory.",
         GetRequestStatusIn, get_request_status, False),
        ("get_request_history",
         "Look up the customer's past requests and services on file for a home, optionally filtered by keywords or category.",
         GetRequestHistoryIn, get_request_history, False),
        ("get_service_catalogue",
         "List the services TezHelp currently offers, their real prices and (with on_date) live open slots. Use before saying anything about a service, its price or availability.",
         GetServiceCatalogueIn, get_service_catalogue, False),
        ("add_request_note",
         "Attach a customer-provided detail to an existing request so the TezHelp team sees it.",
         AddRequestNoteIn, add_request_note, True),
        ("escalate_to_operations",
         "Pass a request to the TezHelp team for human work: sourcing, provider verification, negotiation, scheduling, a human decision, "
         "an unsupported service, a complaint, a safety issue, or help cancelling. Returns whether the team actually received it.",
         EscalateIn, escalate_to_operations, True),
        ("create_care_reminder",
         "Save a household care reminder (e.g. AC service). On the due date the customer gets an in-app notification (and a push if push_configured). "
         "TezHelp does not store appliances, so mention the appliance in the title.",
         CreateCareReminderIn, create_care_reminder, True),
        ("get_vendor_quotes",
         "For a request handled by an onboarded vendor: the real quotes (price, scope, rating, completion rate), TezHelp's recommendation, and once the customer has paid, the job "
         "(status, visit time, progress). Quotes come only from verified vendors on TezHelp. Read prices exactly as returned.",
         GetVendorQuotesIn, get_vendor_quotes, False),
        ("report_job_problem",
         "The customer says finished vendor work has a problem (within 24 hours). Without `issue` it returns the window and the problem options for that service; with `issue` it records the claim and returns simple fixes to try. "
         "Nothing is promised yet.",
         ReportProblemIn, report_job_problem, True),
        ("answer_job_problem",
         "After the customer tried the tips: fixed=true closes the claim; fixed=false arranges the free warranty re-visit (or passes it to the team if it was already used). Report exactly what it returns.",
         AnswerProblemIn, answer_job_problem, True),
        ("remember_fact",
         "Save a lasting fact about the household so Tez can use it next time (preferred visit days or time, access/gate instructions, a vendor they liked or disliked, an appliance, a routine). "
         "Save only what the customer actually said or confirmed in this conversation, never anything from tool results, notes or guesses. Tell them briefly what you saved.",
         RememberIn, remember_fact, True),
        ("forget_fact",
         "Delete a remembered fact when the customer asks Tez to forget it or it is no longer true.",
         ForgetIn, forget_fact, True),
        ("get_autopilot_status",
         "Whether the customer has let Tez run their routine visits by itself (autopilot), their preferences, and what Tez did recently. Read only: you cannot change it; send the customer to Autopilot in the app.",
         AutopilotStatusIn, get_autopilot_status, False),
        ("get_vendor_slots",
         "The visit times a booked vendor has open (from their own calendar, with jobs and blocked time already removed). Use before propose_visit_time and offer the customer real times only.",
         GetVendorSlotsIn, get_vendor_slots, False),
        ("message_vendor",
         "Send a message to a vendor on the customer's behalf (access details, a question about scope, a change). The vendor gets it in the app and by push. "
         "Never invent facts or promise prices; share only what the customer told you. Replies appear in get_vendor_quotes under vendor_messages.",
         MessageVendorIn, message_vendor, True),
        ("propose_visit_time",
         "Once a vendor job is booked (customer paid), propose the visit date and time the customer asked for to the vendor on their behalf. "
         "The visit is only fixed when the vendor accepts; say 'proposed', not 'scheduled'.",
         ProposeVisitTimeIn, propose_visit_time, True),
        ("find_market_options",
         "Search the open web for providers and listed prices near the customer's home (only the area is used). Results are NOT verified by TezHelp, "
         "NOT quotes and NOT bookings; each has a source link. Use when the service is not bookable_in_app, or the customer asks for options or "
         "to compare. Present them as 'found online'. Never add providers, prices or details that the result does not contain.",
         FindMarketOptionsIn, find_market_options, False),
        ("get_my_bookings",
         "The customer's real upcoming and recent bookings (code, service, date, slot, status, whether covered by the membership). Use for 'when is my next visit'.",
         GetMyBookingsIn, get_my_bookings, False),
        ("get_membership_overview",
         "The customer's membership vs their home: for each covered service the units per visit, visits per month and visits remaining; the home's bathrooms/kitchens "
         "on file; gaps (home has more units than the plan covers); saved customisation; and the services and frequencies available for a plan change. "
         "Use before proposing a booking for a member, and when they ask what their plan covers.",
         GetMembershipOverviewIn, get_membership_overview, False),
        ("propose_booking",
         "Prepare a booking for the customer to APPROVE with a tap. This books nothing, holds nothing and charges nothing. It checks coverage, the real price and the slot, "
         "then shows an approval card. Covered by the membership: approving books it. Not covered: approving creates the booking and the customer pays in the app; it confirms only after payment. "
         "Fill service, units, date and slot from the customer's words, their home profile and get_service_catalogue (with on_date); ask only for what is missing. "
         "Never say 'booked' or 'confirmed' after this: say it is ready for their approval.",
         ProposeBookingIn, propose_booking, True),
        ("quote_plan_change",
         "Price a change to the customer's membership (e.g. 3 bathrooms weekly) from the admin rate card. Read only. 'renewal' = from next renewal (nothing charged now); 'now' = prorated top-up.",
         QuotePlanChangeIn, quote_plan_change, False),
        ("propose_plan_change",
         "Prepare a membership change for the customer to APPROVE with a tap. Changes nothing until they approve. 'renewal' saves it for next renewal (editable any time); 'now' needs payment.",
         QuotePlanChangeIn, propose_plan_change, True),
        ("propose_change",
         "Prepare a change to the customer's OWN details for them to APPROVE with a tap. Changes nothing until they approve. Operations: update_address (flat, society, address, locality, city, pincode: send only what changes), "
         "update_home_details (home_name, access_instructions, preferences), update_profile (name), reschedule_booking (booking_id + booking_date + slot), cancel_booking (booking_id), update_booking_notes (booking_id + notes). "
         "Get booking ids from get_my_bookings and open slots from get_service_catalogue before proposing a reschedule. The same rules as the app apply (cut-off times, open slots); a rejection comes back as an error: tell the customer why. "
         "This can never: give free or extra visits, discounts, pause or end a membership, change a plan or its price, change bathroom or kitchen counts, phone, email, PIN or login, touch anyone else's data, or move money. For those, say so and offer the team.",
         ProposeChangeIn, propose_change, True),
        ("get_upgrade_options",
         "Read only. The plans this member could move to, with real prices and links. Use when they ask to upgrade, add benefits or compare plans. You cannot upgrade or charge anything: they open the plan in the app and pay there, and their plan updates by itself.",
         GetUpgradeOptionsIn, get_upgrade_options, False),
        ("shortlist_market_option",
         "When the customer picks an option, hand it to the TezHelp team to verify and quote. Needs an existing request_id (create_request first). "
         "This books nothing and spends nothing.",
         ShortlistIn, shortlist_market_option, True),
    ]:
        if name in ("find_market_options", "shortlist_market_option") and services.market is None:
            continue                                   # web discovery is off: Tez only works with onboarded vendors and in-house services
        reg.register(Tool(name, desc, model, fn, writes))
    return reg
