"""Controlled tool layer: the only way the agent can read or change anything.

Guarantees enforced here (not in the prompt):
  * identity (customer_id/role) is injected from the authenticated principal; tool schemas have no
    customer_id parameter and unknown arguments are rejected (extra="forbid")
  * every input is validated with pydantic before any domain code runs
  * domain/business-rule failures come back as structured errors, never as fake success
  * every call, success or failure, is written to the audit log
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from ..audit import AuditLog
from ..common import DomainError
from ..principal import Principal

log = logging.getLogger("te.tools")


@dataclass
class ToolContext:
    principal: Principal
    conversation_id: str | None
    last_user_message: str
    services: "Services"


@dataclass
class Services:
    homes: Any
    catalogue: Any
    requests: Any
    reminders: Any
    audit: AuditLog
    market: Any = None
    vendor: Any = None                  # VendorBridge: quotes and visit times for onboarded vendors
    actions: Any = None
    memory: Any = None                  # MemoryService
    autopilot: Any = None               # Autopilot (read-only for Tez)


@dataclass
class Tool:
    name: str
    description: str
    model: type[BaseModel]
    handler: Callable[[ToolContext, BaseModel], Any]
    writes: bool = False


def _clean_schema(schema: dict) -> dict:
    schema = dict(schema)
    schema.pop("title", None)
    for prop in schema.get("properties", {}).values():
        prop.pop("title", None)
    return schema


def _validation_message(e: ValidationError) -> str:
    parts = []
    for err in e.errors()[:5]:
        loc = ".".join(str(x) for x in err["loc"]) or "input"
        parts.append(f"{loc}: {err['msg']}")
    return "; ".join(parts)


class ToolRegistry:
    def __init__(self, services: Services):
        self._services = services
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def names(self) -> list[str]:
        return list(self._tools)

    def anthropic_schemas(self) -> list[dict]:
        out = []
        for t in self._tools.values():
            out.append({"name": t.name, "description": t.description,
                        "input_schema": _clean_schema(t.model.model_json_schema())})
        return out

    async def execute(self, name: str, raw_input: Any, *, principal: Principal, conversation_id: str | None,
                last_user_message: str) -> dict:
        audit = self._services.audit
        tool = self._tools.get(name)
        if tool is None:
            await audit.record(customer_id=principal.customer_id, actor="agent", action="tool_call", tool=name,
                         outcome="rejected", conversation_id=conversation_id, input={"raw": str(raw_input)[:500]},
                         error="unknown tool")
            return {"ok": False, "error": {"code": "unknown_tool", "message": f"No such tool: {name}"}}
        try:
            args = tool.model.model_validate(raw_input if isinstance(raw_input, dict) else {})
        except ValidationError as e:
            msg = _validation_message(e)
            await audit.record(customer_id=principal.customer_id, actor="agent", action="tool_call", tool=name,
                         outcome="rejected", conversation_id=conversation_id,
                         input=raw_input if isinstance(raw_input, dict) else {}, error=msg)
            return {"ok": False, "error": {"code": "validation", "message": msg}}

        ctx = ToolContext(principal, conversation_id, last_user_message, self._services)
        try:
            data = await tool.handler(ctx, args)
            await audit.record(customer_id=principal.customer_id, actor="agent", action="tool_call", tool=name,
                         outcome="ok", conversation_id=conversation_id, input=args.model_dump(mode="json"),
                         result=_audit_result(data))
            return {"ok": True, "data": data}
        except DomainError as e:
            await audit.record(customer_id=principal.customer_id, actor="agent", action="tool_call", tool=name,
                         outcome="rejected", conversation_id=conversation_id, input=args.model_dump(mode="json"),
                         error=f"{e.code}: {e.message}")
            return {"ok": False, "error": {"code": e.code, "message": e.message}}
        except Exception as e:  # noqa: BLE001 - never leak internals to the model or customer
            log.exception("tool %s failed", name)
            await audit.record(customer_id=principal.customer_id, actor="agent", action="tool_call", tool=name,
                         outcome="error", conversation_id=conversation_id, input=args.model_dump(mode="json"),
                         error=e.__class__.__name__)
            return {"ok": False, "error": {"code": "internal_error",
                                           "message": "The action failed on our side and nothing was changed. "
                                                      "Do not tell the customer it succeeded."}}


def _audit_result(data: dict) -> dict:
    keys = ("request_id", "reminder_id", "created", "duplicate", "escalated", "status", "saved")
    flat = {k: data[k] for k in keys if k in data}
    if "request" in data and isinstance(data["request"], dict):
        flat["request_id"] = data["request"].get("request_id")
        flat["status"] = data["request"].get("status")
    return flat
