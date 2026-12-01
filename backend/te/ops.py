"""Integration boundary between Tez and TezHelp operations, plus the notifier.

Outbound: Tez -> ops via `OperationsGateway.submit(ticket)`; Tez only tells the customer a request reached the team when
`accepted` is True.
Inbound:  ops -> Tez via the admin endpoints in te/routes.py (TezHelp role "admin"), which call the same RequestService.

Gateways:
  * QueueGateway   (default) writes the ticket to `te_ops_queue` and pushes a notification to active admins.
  * WebhookGateway POSTs HMAC-signed tickets to TE_OPS_WEBHOOK_URL (for an external ops tool).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
from dataclasses import dataclass
from typing import Protocol

import httpx

from .common import now

log = logging.getLogger("te.ops")


@dataclass(frozen=True)
class SubmitResult:
    accepted: bool
    ticket_id: str | None = None
    detail: str = ""


class OperationsGateway(Protocol):
    async def submit(self, ticket: dict) -> SubmitResult: ...


class Notifier(Protocol):
    push_configured: bool

    async def notify(self, user_id: str, title: str, body: str, request_id: str | None = None,
                     ntype: str = "booking_update", dedupe: str | None = None) -> None: ...


class AppNotifier:
    """Uses TezHelp's own notification function: stored in-app and pushed (best effort) through the existing relay."""

    def __init__(self, notify_fn, push_configured: bool):
        self._notify = notify_fn
        self.push_configured = push_configured

    async def notify(self, user_id, title, body, request_id=None, ntype="booking_update", dedupe=None):
        try:
            await self._notify(user_id, ntype, title, body, "/te", True, dedupe)
        except Exception as e:  # noqa: BLE001 - a notification failure must never break a request action
            log.warning("notify failed: %s", e.__class__.__name__)


class QueueGateway:
    def __init__(self, db, notifier: Notifier | None = None):
        self._col, self._db, self._notifier = db.te_ops_queue, db, notifier

    async def submit(self, ticket: dict) -> SubmitResult:
        key = ticket["ticket_key"]
        existing = await self._col.find_one({"_id": key})
        if existing:
            return SubmitResult(True, key, "already queued")
        await self._col.insert_one({**ticket, "_id": key, "status": "open", "created_at": now()})
        if self._notifier:
            title = "Tez: urgent request" if ticket.get("urgency") == "urgent" else "Tez: new request for the team"
            body = f"{ticket['category'].replace('_', ' ')}: {ticket['description'][:100]}"
            async for a in self._db.users.find({"role": "admin", "status": "active"}, {"id": 1}).limit(20):
                await self._notifier.notify(a["id"], title, body, ticket["request_id"], dedupe=f"te-ticket:{key}:{a['id']}")
        return SubmitResult(True, key, "queued")


class WebhookGateway:
    def __init__(self, url: str, secret: str, timeout: float = 8.0, client: httpx.AsyncClient | None = None):
        if not url or not secret:
            raise RuntimeError("TE_OPS_WEBHOOK_URL and TE_OPS_WEBHOOK_SECRET are required for the webhook gateway")
        self._url, self._secret = url, secret
        self._client = client or httpx.AsyncClient(timeout=timeout)

    async def submit(self, ticket: dict) -> SubmitResult:
        body = json.dumps(ticket, default=str, separators=(",", ":")).encode()
        sig = hmac.new(self._secret.encode(), body, hashlib.sha256).hexdigest()
        try:
            r = await self._client.post(self._url, content=body, headers={
                "content-type": "application/json", "x-te-signature": sig, "idempotency-key": ticket["ticket_key"]})
        except httpx.HTTPError as e:
            return SubmitResult(False, None, f"ops system unreachable: {e.__class__.__name__}")
        if r.status_code >= 300:
            return SubmitResult(False, None, f"ops system rejected ticket (HTTP {r.status_code})")
        return SubmitResult(True, ticket["ticket_key"], "delivered")
