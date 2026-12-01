"""Audit trail. Writes into TezHelp's existing `audit_logs` collection (so the admin Audit screen shows it),
with every action prefixed `te.`. Every tool call, success or failure, is recorded; secrets are scrubbed."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

SENSITIVE_KEYS = {"authorization", "token", "secret", "password", "pin", "api_key"}


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("[redacted]" if k.lower() in SENSITIVE_KEYS else _scrub(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, str) and len(value) > 2000:
        return value[:2000] + "…[truncated]"
    return value


class AuditLog:
    def __init__(self, db):
        self._col = db.audit_logs

    async def record(self, *, customer_id: str, actor: str, action: str, outcome: str,
                     conversation_id: str | None = None, tool: str | None = None, input: dict | None = None,
                     result: dict | None = None, error: str | None = None, actor_id: str | None = None) -> None:
        inp = _scrub(input or {})
        await self._col.insert_one({
            "id": str(uuid.uuid4()),
            "actor_id": actor_id or (customer_id if actor in ("agent", "customer") else actor),
            "actor_name": {"agent": "Tez", "customer": "customer", "operations": "operations"}.get(actor, actor),
            "action": f"te.{action}", "entity": "te_request" if inp.get("request_id") else "te",
            "entity_id": str(inp.get("request_id") or conversation_id or ""),
            "details": {"customer_id": customer_id, "actor": actor, "tool": tool, "outcome": outcome,
                        "conversation_id": conversation_id, "input": inp, "result": _scrub(result or {}), "error": error},
            "created_at": datetime.now(timezone.utc).isoformat(),
        })

    async def for_customer(self, customer_id: str, limit: int = 100) -> list[dict]:
        cur = self._col.find({"action": {"$regex": "^te\\."}, "details.customer_id": customer_id}, {"_id": 0}) \
            .sort("created_at", -1).limit(limit)
        return await cur.to_list(limit)
