"""Request management: creation, details, status, history, notes, escalation, and the
validated lifecycle. This is the only code that writes to `te_requests`.

Actors
  * te/customer-via-tools : create, update_details, add_note, escalate  (no status control)
  * customer (explicit authenticated UI/API action): approve, cancel, report_issue
  * operations (role=operations): transitions, proposals, assignment, provider, notes
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal

from pymongo.errors import DuplicateKeyError

from . import lifecycle as lc
from .audit import AuditLog
from .catalogue import ServiceCatalogue
from .common import DomainError, as_utc, iso, new_id, now
from .homes import HomeContextService
from .lifecycle import S, Status
from .principal import Principal

URGENCY = ("low", "normal", "high", "urgent")
EDITABLE_STATUSES = {S.SUBMITTED, S.UNDER_REVIEW, S.CLARIFICATION_REQUIRED, S.SOURCING, S.QUOTE_PENDING}
ESCALATION_REASONS = ("sourcing", "provider_verification", "negotiation", "scheduling",
                      "human_decision", "unsupported_service", "complaint", "safety", "cancellation_help", "other")
OPS_TEAM = "TezHelp Operations"

NEXT_STEP = {
    S.SUBMITTED: "The TezHelp team will pick this up. No provider, price or time has been arranged yet.",
    S.UNDER_REVIEW: "The team is reviewing the request. No provider, price or time has been arranged yet.",
    S.CLARIFICATION_REQUIRED: "The team needs more information from the customer. Check notes for the question.",
    S.SOURCING: "The team is looking for a suitable provider. Nothing is arranged yet.",
    S.QUOTE_PENDING: "The team is waiting on a quote. No price is confirmed yet.",
    S.PROPOSAL_READY: "A proposal is being prepared. Nothing to show the customer yet.",
    S.AWAITING_CUSTOMER_APPROVAL: ("A proposal is waiting. The customer must approve it themselves with the "
                                   "Approve button in the app; Tez cannot approve or pay on their behalf."),
    S.APPROVED: "Customer approved. The team is confirming the arrangement.",
    S.PAYMENT_PENDING: "Payment is pending. Payment is completed outside the chat; Tez cannot take payment.",
    S.CONFIRMED: "Confirmed by the team.",
    S.SCHEDULED: "Scheduled by the team.",
    S.IN_PROGRESS: "Work is in progress.",
    S.COMPLETED: "The team marked the work completed. The customer can report an issue.",
    S.ISSUE_REPORTED: "An issue was reported and the team is looking into it.",
    S.RESOLUTION_IN_PROGRESS: "The team is fixing the reported issue.",
    S.RESOLVED: "The reported issue was marked resolved.",
    S.CANCELLED: "This request was cancelled.",
    S.UNABLE_TO_FULFILL: "TezHelp could not fulfil this request.",
    S.CLOSED: "This request is closed.",
}

EXPLORATORY_NEXT = ("TezHelp doesn't list this service yet. The team will look into whether they can help. "
                    "Nothing is arranged, and no provider, price or time is confirmed.")


def _tokens(text: str | None) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 2]


def _ser(obj):
    if isinstance(obj, dict):
        return {k: _ser(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_ser(v) for v in obj]
    return iso(obj)


def rupees(amount_minor: int) -> str:
    return f"₹{amount_minor / 100:,.2f}".replace(".00", "")


class RequestService:
    def __init__(self, db, homes: HomeContextService, catalogue: ServiceCatalogue, gateway, notifier,
                 audit: AuditLog):
        self._col = db.te_requests
        self._homes = homes
        self._catalogue = catalogue
        self._gateway = gateway
        self._notifier = notifier
        self._audit = audit
        self.vendor_dispatch = None                   # async (request_id) -> int vendors asked; set by the runtime

    # ------------------------------------------------------------------ access
    def _scope(self, principal: Principal, request_id: str) -> dict:
        q: dict = {"_id": request_id}
        if not principal.is_operations:
            q["customer_id"] = principal.customer_id
        return q

    async def _get(self, principal: Principal, request_id: str) -> dict:
        doc = await self._col.find_one(self._scope(principal, request_id))
        if not doc:
            raise DomainError("not_found", "No such request on this account.")  # never reveal other customers' ids
        return doc

    # ------------------------------------------------------------------ views
    def customer_view(self, doc: dict) -> dict:
        status = Status(doc["status"])
        p = doc.get("proposal")
        show_proposal = p and (status in {S.AWAITING_CUSTOMER_APPROVAL} or doc.get("approval")
                               or status in {S.CANCELLED, S.UNABLE_TO_FULFILL, S.CLOSED})
        view = {
            "request_id": doc["_id"], "home_id": doc["home_id"], "category": doc["category"],
            "subcategory": doc.get("subcategory"), "description": doc["description"],
            "urgency": doc["urgency"], "preferred_time": doc.get("preferred_time"),
            "status": status.value, "status_label": lc.CUSTOMER_LABELS[status],
            "what_happens_next": (EXPLORATORY_NEXT if doc.get("exploratory") and status in {S.SUBMITTED, S.UNDER_REVIEW, S.SOURCING}
                                  else NEXT_STEP[status]),
            "exploratory": bool(doc.get("exploratory")),
            "handled_by": OPS_TEAM if doc.get("assigned_owner") else None,
            "handed_to_operations": (doc.get("ops_handoff") or {}).get("status") == "queued",
            "provider": ({"name": doc["provider"]["name"]} if doc.get("provider") and status in {
                S.CONFIRMED, S.SCHEDULED, S.IN_PROGRESS, S.COMPLETED, S.ISSUE_REPORTED,
                S.RESOLUTION_IN_PROGRESS, S.RESOLVED, S.CLOSED} else None),
            "scheduled_for": doc.get("scheduled_for") if status in {S.SCHEDULED, S.IN_PROGRESS, S.COMPLETED} else None,
            "proposal": None,
            "approved": bool(doc.get("approval")),
            "payment_confirmed": bool(doc.get("payment")),
            "timeline": [e for e in doc.get("timeline", []) if e.get("visible", True)][-15:],
            "notes": [{"at": n["at"], "author": n["author"], "text": n["text"]}
                      for n in doc.get("notes", []) if n["visibility"] == "shared"][-10:],
            "created_at": doc["created_at"], "updated_at": doc["updated_at"],
        }
        if show_proposal:
            view["proposal"] = {"proposal_id": p["proposal_id"], "provider_name": p.get("provider_name"),
                                "amount_inr": p["amount_minor"] / 100, "amount_display": rupees(p["amount_minor"]),
                                "description": p.get("description"), "valid_until": p.get("valid_until"),
                                "scheduled_for": p.get("scheduled_for"), "status": p["status"]}
        return _ser(view)

    def ops_view(self, doc: dict) -> dict:
        d = {k: v for k, v in doc.items() if k != "idempotency_key"}
        d["request_id"] = d.pop("_id")
        return _ser(d)

    @staticmethod
    def _summary(doc: dict) -> dict:
        return {"request_id": doc["_id"], "category": doc["category"], "subcategory": doc.get("subcategory"),
                "status": doc["status"], "status_label": lc.CUSTOMER_LABELS[Status(doc["status"])],
                "description": doc["description"][:160], "home_id": doc["home_id"],
                "created_at": iso(doc["created_at"]), "updated_at": iso(doc["updated_at"])}

    # ------------------------------------------------------------------ create
    async def create(self, principal: Principal, *, home_id: str | None, original_message: str, category: str,
               subcategory: str | None, description: str, urgency: str, preferred_time: str | None,
               conversation_id: str | None, idempotency_key: str | None) -> dict:
        category = category.strip().lower().replace(" ", "_")
        if not re.fullmatch(r"[a-z0-9_]{2,40}", category):
            raise DomainError("validation", "category must be a short lowercase slug like 'appliance_repair'.")
        description = description.strip()
        if not (5 <= len(description) <= 1000):
            raise DomainError("validation", "description must be 5-1000 characters.")
        if urgency not in URGENCY:
            raise DomainError("validation", f"urgency must be one of {URGENCY}")
        home = await self._homes.require_home(principal, home_id)

        if idempotency_key:
            existing = await self._col.find_one({"customer_id": principal.customer_id, "idempotency_key": idempotency_key})
            if existing:
                return {**self.customer_view(existing), "created": False, "duplicate": True}

        match = await self._catalogue.match(category, subcategory)
        exploratory = match is None or match.get("status") not in ("supported", "bookable_in_app")
        ts = now()
        doc = {
            "_id": new_id("REQ"), "customer_id": principal.customer_id, "home_id": home["id"],
            "original_message": original_message.strip()[:2000], "category": category,
            "subcategory": (subcategory or "").strip().lower() or None, "description": description,
            "attachments": [], "urgency": urgency, "preferred_time": (preferred_time or "").strip()[:120] or None,
            "status": S.SUBMITTED.value, "assigned_owner": None, "provider": None, "scheduled_for": None,
            "timeline": [{"at": ts, "status": S.SUBMITTED.value, "actor": "te",
                          "summary": "Request created from conversation", "visible": True}],
            "notes": [], "revisions": [], "escalations": [], "proposal": None, "approval": None, "payment": None,
            "exploratory": exploratory, "catalogue_key": (match or {}).get("key"),
            "ops_handoff": None, "idempotency_key": idempotency_key, "conversation_id": conversation_id,
            "version": 1, "created_at": ts, "updated_at": ts,
        }
        try:
            await self._col.insert_one(doc)
        except DuplicateKeyError:
            existing = await self._col.find_one({"customer_id": principal.customer_id, "idempotency_key": idempotency_key})
            if existing:
                return {**self.customer_view(existing), "created": False, "duplicate": True}
            raise

        await self._handoff(doc, kind="intake", requires=["intake"], summary=None)
        asked = 0
        if (match or {}).get("fulfilment") == "vendor_network" and self.vendor_dispatch:
            try:
                asked = await self.vendor_dispatch(doc["_id"])
            except Exception:  # noqa: BLE001 - the team still has the request; quotes can be requested by the agent scan
                asked = 0
        doc = await self._col.find_one({"_id": doc["_id"]})
        return {**self.customer_view(doc), "created": True, "duplicate": False,
                "catalogue_status": (match or {}).get("status", "not_in_catalogue"),
                "fulfilment": (match or {}).get("fulfilment"), "vendors_asked_for_quotes": asked}

    # ------------------------------------------------------------------ ops handoff
    async def _handoff(self, doc: dict, *, kind: str, requires: list[str], summary: str | None):
        key = f"{doc['_id']}:{kind}" + (f":{requires[0]}" if kind == "escalation" else "")
        ticket = {"ticket_key": key, "kind": kind, "request_id": doc["_id"], "customer_id": doc["customer_id"],
                  "home_id": doc["home_id"], "category": doc["category"], "subcategory": doc.get("subcategory"),
                  "description": doc["description"], "urgency": doc["urgency"],
                  "preferred_time": doc.get("preferred_time"), "exploratory": bool(doc.get("exploratory")),
                  "requires": requires, "summary": summary, "created_by": "te", "at": now().isoformat()}
        result = await self._gateway.submit(ticket)
        status = "queued" if result.accepted else "failed"
        update = {"ops_handoff": {"status": status, "ticket_id": result.ticket_id, "detail": result.detail,
                                  "at": now()}, "updated_at": now()}
        if result.accepted:
            update["assigned_owner"] = OPS_TEAM
        await self._col.update_one({"_id": doc["_id"]}, {"$set": update})
        return result

    # ------------------------------------------------------------------ update details
    async def update_details(self, principal: Principal, request_id: str, *, description: str | None,
                       urgency: str | None, preferred_time: str | None, subcategory: str | None) -> dict:
        doc = await self._get(principal, request_id)
        status = Status(doc["status"])
        if status not in EDITABLE_STATUSES:
            raise DomainError("invalid_state",
                              f"The request is '{status.value}', so its details can no longer be edited by Tez. "
                              "Use add_request_note or escalate_to_operations so the team can handle the change.")
        changes: dict = {}
        if description is not None:
            description = description.strip()
            if not (5 <= len(description) <= 1000):
                raise DomainError("validation", "description must be 5-1000 characters.")
            changes["description"] = description
        if urgency is not None:
            if urgency not in URGENCY:
                raise DomainError("validation", f"urgency must be one of {URGENCY}")
            changes["urgency"] = urgency
        if preferred_time is not None:
            changes["preferred_time"] = preferred_time.strip()[:120] or None
        if subcategory is not None:
            changes["subcategory"] = subcategory.strip().lower() or None
        changes = {k: v for k, v in changes.items() if doc.get(k) != v}
        if not changes:
            raise DomainError("validation", "Nothing to change: no supplied field differs from the current value.")

        ts = now()
        event = {"at": ts, "status": status.value, "actor": "te",
                 "summary": "Customer updated: " + ", ".join(sorted(changes)), "visible": True}
        res = await self._col.update_one(
            {"_id": request_id, "customer_id": doc["customer_id"], "version": doc["version"]},
            {"$set": {**changes, "updated_at": ts}, "$inc": {"version": 1},
             "$push": {"timeline": event, "revisions": {"at": ts, "before": {k: doc.get(k) for k in changes}}}})
        if res.matched_count == 0:
            raise DomainError("conflict", "The request changed while updating; fetch the status and retry.")
        fresh = await self._col.find_one({"_id": request_id})
        if status == S.CLARIFICATION_REQUIRED:
            fresh = await self._transition(fresh, S.UNDER_REVIEW, actor="customer", summary="Customer supplied more details")
        elif status in {S.UNDER_REVIEW, S.SOURCING, S.QUOTE_PENDING} and (fresh.get("ops_handoff") or {}).get("status") == "queued":
            await self._handoff(fresh, kind="escalation", requires=["customer_update"],
                          summary="Customer changed: " + ", ".join(sorted(changes)))
            fresh = await self._col.find_one({"_id": request_id})
        return {**self.customer_view(fresh), "updated_fields": sorted(changes)}

    # ------------------------------------------------------------------ status / history
    async def get_status(self, principal: Principal, *, request_id: str | None, query: str | None) -> dict:
        if request_id:
            return {"request": self.customer_view(await self._get(principal, request_id))}
        docs = await self._col.find({"customer_id": principal.customer_id}).sort("updated_at", -1).limit(50).to_list(50)
        active = [d for d in docs if Status(d["status"]) not in lc.INACTIVE]
        pool = active or docs[:5]
        toks = _tokens(query)
        matched = [d for d in pool if not toks or any(t in f"{d['category']} {d.get('subcategory') or ''} {d['description']}".lower() for t in toks)]
        if not docs:
            return {"requests": [], "note": "This customer has no requests yet."}
        if len(matched) == 1:
            return {"request": self.customer_view(matched[0])}
        if matched:
            return {"requests": [self._summary(d) for d in matched[:10]],
                    "note": "Several requests match; ask which one, or use a request_id."}
        return {"requests": [self._summary(d) for d in pool[:10]],
                "note": "No request matched that description. These are the customer's recent requests."}

    async def history(self, principal: Principal, *, home_id: str | None, category: str | None,
                query: str | None, limit: int) -> list[dict]:
        q: dict = {"customer_id": principal.customer_id}
        if home_id:
            await self._homes.require_home(principal, home_id)
            q["home_id"] = home_id
        if category:
            q["category"] = category.strip().lower().replace(" ", "_")
        docs = await self._col.find(q).sort("created_at", -1).limit(100).to_list(100)
        toks = _tokens(query)
        if toks:
            docs = [d for d in docs if any(t in f"{d['category']} {d.get('subcategory') or ''} {d['description']}".lower() for t in toks)]
        return [self._summary(d) for d in docs[:max(1, min(limit, 25))]]

    # ------------------------------------------------------------------ notes
    async def add_note(self, principal: Principal, request_id: str, text: str, *, author: str = "te",
                 visibility: str = "shared") -> dict:
        doc = await self._get(principal, request_id)
        if Status(doc["status"]) in lc.TERMINAL:
            raise DomainError("invalid_state", "This request is closed; notes can no longer be added.")
        text = text.strip()
        if not (1 <= len(text) <= 1000):
            raise DomainError("validation", "note must be 1-1000 characters.")
        if not principal.is_operations:
            author, visibility = "te" if author == "te" else "customer", "shared"   # customers can't write internal notes
        note = {"note_id": new_id("NOTE", 6), "at": now(), "author": author, "visibility": visibility, "text": text}
        await self._col.update_one({"_id": request_id}, {"$push": {"notes": note}, "$set": {
            "updated_at": now(), **({"ops_unseen_note": True} if not principal.is_operations else {})}})
        return {"request_id": request_id, "note_id": note["note_id"], "saved": True}

    # ------------------------------------------------------------------ escalation
    async def escalate(self, principal: Principal, request_id: str, *, requires: str, summary: str) -> dict:
        doc = await self._get(principal, request_id)
        status = Status(doc["status"])
        if status in lc.TERMINAL or status in {S.CANCELLED}:
            raise DomainError("invalid_state", f"The request is '{status.value}' and cannot be escalated.")
        if requires not in ESCALATION_REASONS:
            raise DomainError("validation", f"requires must be one of {ESCALATION_REASONS}")
        summary = summary.strip()
        if not (5 <= len(summary) <= 800):
            raise DomainError("validation", "summary must be 5-800 characters.")

        already = any(e["requires"] == requires and e.get("accepted") for e in doc.get("escalations", []))
        result = await self._handoff(doc, kind="escalation", requires=[requires], summary=summary)
        ts = now()
        if result.accepted and not already:
            await self._col.update_one({"_id": request_id}, {"$push": {
                "escalations": {"at": ts, "requires": requires, "summary": summary, "accepted": True,
                                "ticket_id": result.ticket_id},
                "timeline": {"at": ts, "status": doc["status"], "actor": "te", "visible": True,
                             "summary": f"Passed to the TezHelp team ({requires.replace('_', ' ')})"}}})
        fresh = await self._col.find_one({"_id": request_id})
        if result.accepted and Status(fresh["status"]) == S.SUBMITTED:
            fresh = await self._transition(fresh, S.UNDER_REVIEW, actor="system", summary="Picked up for review after escalation")
        return {"escalated": result.accepted, "already_escalated": already and result.accepted,
                "ticket_id": result.ticket_id, "detail": result.detail,
                "request": self.customer_view(fresh)}

    # ------------------------------------------------------------------ lifecycle
    async def _transition(self, doc: dict, target: Status, *, actor: str, summary: str | None = None,
                    extra_set: dict | None = None, visible: bool = True) -> dict:
        current = Status(doc["status"])
        if not lc.can_transition(current, target):
            allowed = ", ".join(sorted(s.value for s in lc.TRANSITIONS[current])) or "none"
            raise DomainError("invalid_state", f"Cannot move from '{current.value}' to '{target.value}'. Allowed: {allowed}.")
        if target not in lc.ACTOR_CAN_ENTER[actor]:
            raise DomainError("forbidden", f"{actor} may not move a request to '{target.value}'.")
        if actor == "customer":
            if target == S.ISSUE_REPORTED and current not in {S.COMPLETED, S.RESOLVED}:
                raise DomainError("invalid_state", "An issue can only be reported after the work is completed.")
            if target == S.UNDER_REVIEW and current != S.CLARIFICATION_REQUIRED:
                raise DomainError("forbidden", "Customers can only answer a clarification request.")
        if target in lc.REQUIRES_APPROVAL and not doc.get("approval"):
            raise DomainError("approval_required", f"'{target.value}' requires the customer's recorded approval first.")
        if target in {S.PROPOSAL_READY, S.AWAITING_CUSTOMER_APPROVAL} and not doc.get("proposal"):
            raise DomainError("proposal_required", f"'{target.value}' requires a proposal on the request.")
        ts = now()
        sets = {"status": target.value, "updated_at": ts, **(extra_set or {})}
        if current in {S.AWAITING_CUSTOMER_APPROVAL, S.PROPOSAL_READY} and target in {S.SOURCING, S.CANCELLED, S.UNABLE_TO_FULFILL}:
            if doc.get("proposal") and not doc.get("approval"):
                sets["proposal.status"] = "withdrawn"
        event = {"at": ts, "status": target.value, "actor": actor, "visible": visible,
                 "summary": summary or lc.CUSTOMER_LABELS[target]}
        res = await self._col.update_one({"_id": doc["_id"], "status": current.value, "version": doc["version"]},
                                   {"$set": sets, "$inc": {"version": 1}, "$push": {"timeline": event}})
        if res.matched_count == 0:
            raise DomainError("conflict", "The request was changed by someone else; reload and retry.")
        fresh = await self._col.find_one({"_id": doc["_id"]})
        if actor == "operations" or target in {S.UNDER_REVIEW} and actor == "system":
            await self._notifier.notify(doc["customer_id"], f"Update on your {doc['category'].replace('_', ' ')} request",
                                  lc.CUSTOMER_LABELS[target], doc["_id"])
        return fresh

    # ---- operations actions
    def _require_ops(self, principal: Principal) -> None:
        if not principal.is_operations:
            raise DomainError("forbidden", "Operations role required.")

    async def ops_transition(self, principal: Principal, request_id: str, target: str, *, note: str | None = None,
                       payment_reference: str | None = None, scheduled_for: str | None = None) -> dict:
        self._require_ops(principal)
        doc = await self._get(principal, request_id)
        try:
            tgt = lc.parse(target)
        except ValueError as e:
            raise DomainError("validation", str(e)) from e
        extra: dict = {}
        if doc["status"] == S.PAYMENT_PENDING.value and tgt == S.CONFIRMED:
            if not payment_reference:
                raise DomainError("validation", "payment_reference is required to confirm after payment_pending.")
        if payment_reference:
            extra["payment"] = {"reference": payment_reference, "recorded_by": principal.customer_id, "at": now()}
        if scheduled_for:
            extra["scheduled_for"] = scheduled_for
        fresh = await self._transition(doc, tgt, actor="operations", summary=note, extra_set=extra)
        await self._audit.record(customer_id=doc["customer_id"], actor="operations", action="request.transition",
                           outcome="ok", input={"request_id": request_id, "to": tgt.value, "by": principal.customer_id})
        return self.ops_view(fresh)

    async def ops_set_proposal(self, principal: Principal, request_id: str, *, provider_name: str, amount_inr: Decimal,
                         description: str, valid_until: datetime | None, scheduled_for: str | None) -> dict:
        self._require_ops(principal)
        doc = await self._get(principal, request_id)
        if Status(doc["status"]) not in {S.UNDER_REVIEW, S.SOURCING, S.QUOTE_PENDING, S.PROPOSAL_READY,
                                         S.AWAITING_CUSTOMER_APPROVAL}:
            raise DomainError("invalid_state", "A proposal can only be set while the request is being reviewed or sourced.")
        if doc.get("approval"):
            raise DomainError("invalid_state", "This request already has an approved proposal.")
        if amount_inr < 0 or amount_inr != amount_inr.quantize(Decimal("0.01")):
            raise DomainError("validation", "amount_inr must be >= 0 with at most 2 decimals.")
        proposal = {"proposal_id": new_id("PRP", 6), "provider_name": provider_name.strip(),
                    "amount_minor": int(amount_inr * 100), "description": description.strip(),
                    "valid_until": valid_until, "scheduled_for": scheduled_for, "status": "open",
                    "created_by": principal.customer_id, "created_at": now()}
        res = await self._col.update_one({"_id": request_id, "version": doc["version"]},
                                   {"$set": {"proposal": proposal, "updated_at": now()}, "$inc": {"version": 1}})
        if res.matched_count == 0:
            raise DomainError("conflict", "The request changed; reload and retry.")
        fresh = await self._col.find_one({"_id": request_id})
        if Status(fresh["status"]) != S.PROPOSAL_READY:
            fresh = await self._transition(fresh, S.PROPOSAL_READY, actor="operations", summary="Proposal prepared", visible=False)
        await self._audit.record(customer_id=doc["customer_id"], actor="operations", action="request.set_proposal",
                           outcome="ok", input={"request_id": request_id, "amount_minor": proposal["amount_minor"]})
        return self.ops_view(fresh)

    async def ops_publish_proposal(self, principal: Principal, request_id: str) -> dict:
        """Presents the current proposal to the customer for approval."""
        self._require_ops(principal)
        doc = await self._get(principal, request_id)
        fresh = await self._transition(doc, S.AWAITING_CUSTOMER_APPROVAL, actor="operations",
                                 summary="A proposal is ready for your approval")
        return self.ops_view(fresh)

    async def ops_assign(self, principal: Principal, request_id: str, *, owner: str | None, provider_name: str | None,
                   provider_id: str | None) -> dict:
        self._require_ops(principal)
        doc = await self._get(principal, request_id)
        sets: dict = {"updated_at": now()}
        if owner:
            sets["assigned_owner"] = owner.strip()
        if provider_name:
            sets["provider"] = {"name": provider_name.strip(), "id": provider_id}
        await self._col.update_one({"_id": request_id}, {"$set": sets})
        return self.ops_view(await self._col.find_one({"_id": request_id}))

    async def ops_queue(self, principal: Principal, status: str | None, limit: int = 50) -> list[dict]:
        self._require_ops(principal)
        q = {"status": status} if status else {"status": {"$nin": [s.value for s in lc.INACTIVE]}}
        docs = await self._col.find(q).sort("created_at", 1).limit(limit).to_list(limit)
        return [self._summary(d) | {"customer_id": d["customer_id"], "urgency": d["urgency"]} for d in docs]

    # ---- customer actions (authenticated, explicit; never reachable through the LLM)
    async def customer_approve(self, principal: Principal, request_id: str, *, proposal_id: str, confirmed_amount_inr: Decimal) -> dict:
        doc = await self._get(principal, request_id)
        if Status(doc["status"]) != S.AWAITING_CUSTOMER_APPROVAL:
            raise DomainError("invalid_state", "There is no proposal awaiting your approval on this request.")
        p = doc.get("proposal")
        if not p or p["status"] != "open" or p["proposal_id"] != proposal_id:
            raise DomainError("conflict", "That proposal is no longer current. Please review the latest proposal.")
        if p.get("valid_until") and as_utc(p["valid_until"]) < now():
            raise DomainError("conflict", "This proposal has expired. Ask for an updated one.")
        if int((confirmed_amount_inr * 100).to_integral_value()) != p["amount_minor"]:
            raise DomainError("conflict", "The amount you confirmed does not match the proposal.")
        approval = {"approved_at": now(), "approved_by": principal.customer_id, "proposal_id": proposal_id,
                    "amount_minor": p["amount_minor"], "channel": "customer_action"}
        fresh = await self._transition(doc, S.APPROVED, actor="customer", summary="You approved the proposal",
                                 extra_set={"approval": approval, "proposal.status": "accepted"})
        await self._audit.record(customer_id=principal.customer_id, actor="customer", action="request.approve",
                           outcome="ok", input={"request_id": request_id, "proposal_id": proposal_id,
                                                "amount_minor": p["amount_minor"]})
        return self.customer_view(fresh)

    async def customer_cancel(self, principal: Principal, request_id: str, reason: str | None) -> dict:
        doc = await self._get(principal, request_id)
        fresh = await self._transition(doc, S.CANCELLED, actor="customer", summary="You cancelled this request")
        # providers who are still waiting or have quoted must not stay open: close them so no quote can be paid for a cancelled request
        await self._col.database.vendor_leads.update_many({"request_id": request_id, "status": {"$in": ["open", "quoted"]}},
                                                          {"$set": {"status": "lost", "request_cancelled": True}})
        if reason:
            await self.add_note(principal, request_id, f"Cancellation reason: {reason}", author="customer")
            fresh = await self._col.find_one({"_id": request_id})
        await self._audit.record(customer_id=principal.customer_id, actor="customer", action="request.cancel",
                           outcome="ok", input={"request_id": request_id})
        return self.customer_view(fresh)

    async def customer_report_issue(self, principal: Principal, request_id: str, description: str) -> dict:
        doc = await self._get(principal, request_id)
        fresh = await self._transition(doc, S.ISSUE_REPORTED, actor="customer", summary="You reported an issue")
        await self.add_note(principal, request_id, f"Issue reported: {description}", author="customer")
        await self._audit.record(customer_id=principal.customer_id, actor="customer", action="request.report_issue",
                           outcome="ok", input={"request_id": request_id})
        return self.customer_view(await self._col.find_one({"_id": request_id}))
