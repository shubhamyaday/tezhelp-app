"""Request lifecycle: statuses, allowed transitions, and who may trigger them.

The backend enforces this table. The LLM cannot change status directly: it has no
status-changing tool, and the only transitions reachable from agent tools are the
two marked AGENT_TRIGGERED below.
"""
from __future__ import annotations

from enum import Enum


class Status(str, Enum):
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    CLARIFICATION_REQUIRED = "clarification_required"
    SOURCING = "sourcing"
    QUOTE_PENDING = "quote_pending"
    PROPOSAL_READY = "proposal_ready"
    AWAITING_CUSTOMER_APPROVAL = "awaiting_customer_approval"
    APPROVED = "approved"
    PAYMENT_PENDING = "payment_pending"
    CONFIRMED = "confirmed"
    SCHEDULED = "scheduled"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    ISSUE_REPORTED = "issue_reported"
    RESOLUTION_IN_PROGRESS = "resolution_in_progress"
    RESOLVED = "resolved"
    CANCELLED = "cancelled"
    UNABLE_TO_FULFILL = "unable_to_fulfill"
    CLOSED = "closed"


S = Status

TRANSITIONS: dict[Status, set[Status]] = {
    S.SUBMITTED: {S.UNDER_REVIEW, S.CLARIFICATION_REQUIRED, S.SOURCING, S.CANCELLED, S.UNABLE_TO_FULFILL},
    S.UNDER_REVIEW: {S.CLARIFICATION_REQUIRED, S.SOURCING, S.QUOTE_PENDING, S.PROPOSAL_READY,
                     S.CANCELLED, S.UNABLE_TO_FULFILL},
    S.CLARIFICATION_REQUIRED: {S.UNDER_REVIEW, S.SOURCING, S.CANCELLED, S.UNABLE_TO_FULFILL},
    S.SOURCING: {S.QUOTE_PENDING, S.PROPOSAL_READY, S.CLARIFICATION_REQUIRED, S.CANCELLED, S.UNABLE_TO_FULFILL},
    S.QUOTE_PENDING: {S.PROPOSAL_READY, S.SOURCING, S.CLARIFICATION_REQUIRED, S.CANCELLED, S.UNABLE_TO_FULFILL},
    S.PROPOSAL_READY: {S.AWAITING_CUSTOMER_APPROVAL, S.SOURCING, S.CANCELLED, S.UNABLE_TO_FULFILL},
    S.AWAITING_CUSTOMER_APPROVAL: {S.APPROVED, S.SOURCING, S.PROPOSAL_READY, S.CANCELLED, S.UNABLE_TO_FULFILL},
    S.APPROVED: {S.PAYMENT_PENDING, S.CONFIRMED, S.CANCELLED},
    S.PAYMENT_PENDING: {S.CONFIRMED, S.CANCELLED},
    S.CONFIRMED: {S.SCHEDULED, S.IN_PROGRESS, S.CANCELLED},
    S.SCHEDULED: {S.IN_PROGRESS, S.CONFIRMED, S.CANCELLED},
    S.IN_PROGRESS: {S.COMPLETED, S.ISSUE_REPORTED},
    S.COMPLETED: {S.ISSUE_REPORTED, S.CLOSED},
    S.ISSUE_REPORTED: {S.RESOLUTION_IN_PROGRESS, S.RESOLVED},
    S.RESOLUTION_IN_PROGRESS: {S.RESOLVED, S.ISSUE_REPORTED},
    S.RESOLVED: {S.CLOSED, S.ISSUE_REPORTED},
    S.CANCELLED: {S.CLOSED},
    S.UNABLE_TO_FULFILL: {S.CLOSED},
    S.CLOSED: set(),
}

TERMINAL = {S.CLOSED}
INACTIVE = {S.CANCELLED, S.UNABLE_TO_FULFILL, S.CLOSED, S.RESOLVED, S.COMPLETED}

# Which actor may trigger a transition *into* a status.
#  - customer:   explicit, authenticated customer actions (UI buttons / API), never the LLM
#  - operations: TezHelp operations staff or systems
#  - system:     backend side-effects (e.g. escalation moving submitted -> under_review)
ACTOR_CAN_ENTER: dict[str, set[Status]] = {
    "customer": {S.APPROVED, S.CANCELLED, S.ISSUE_REPORTED, S.UNDER_REVIEW},
    "operations": set(Status) - {S.APPROVED},          # only the customer can approve
    # Escalating only moves a request to "under_review". Operations moves it to "sourcing"
    # when a human actually starts sourcing; Tez must never imply that has happened.
    "system": {S.UNDER_REVIEW},
}

# Entering these statuses requires prior customer approval on record.
REQUIRES_APPROVAL = {S.PAYMENT_PENDING, S.CONFIRMED, S.SCHEDULED, S.IN_PROGRESS}

CUSTOMER_LABELS = {
    S.SUBMITTED: "Submitted — waiting for the TezHelp team to pick it up",
    S.UNDER_REVIEW: "Being reviewed by the TezHelp team",
    S.CLARIFICATION_REQUIRED: "We need a bit more information from you",
    S.SOURCING: "The TezHelp team is finding the right provider",
    S.QUOTE_PENDING: "Waiting on a quote",
    S.PROPOSAL_READY: "A proposal is being prepared for you",
    S.AWAITING_CUSTOMER_APPROVAL: "Waiting for your approval",
    S.APPROVED: "Approved by you — being confirmed",
    S.PAYMENT_PENDING: "Waiting for payment",
    S.CONFIRMED: "Confirmed",
    S.SCHEDULED: "Scheduled",
    S.IN_PROGRESS: "Work in progress",
    S.COMPLETED: "Completed",
    S.ISSUE_REPORTED: "Issue reported — the team is looking into it",
    S.RESOLUTION_IN_PROGRESS: "Fixing the reported issue",
    S.RESOLVED: "Issue resolved",
    S.CANCELLED: "Cancelled",
    S.UNABLE_TO_FULFILL: "We couldn't fulfil this request",
    S.CLOSED: "Closed",
}


def parse(value: str) -> Status:
    try:
        return Status(value)
    except ValueError as e:
        raise ValueError(f"unknown status: {value}") from e


def can_transition(current: Status, target: Status) -> bool:
    return target in TRANSITIONS[current]
