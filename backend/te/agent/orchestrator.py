"""Tez's agent loop: Claude + controlled tools + grounding guard.

One call to `run_turn` handles one customer message end to end:
  load conversation -> (idempotency check) -> loop { model call -> execute tools -> feed results back }
  -> grounding check on the final reply -> persist -> structured response.

The model never sees or supplies identity; tools get the authenticated principal from here.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from ..audit import AuditLog
from ..common import DomainError, now
from ..principal import Principal
from ..tools.registry import ToolRegistry
from .conversations import ConversationStore, window
from .llm import LLM, LLMUnavailable
from .prompt import build_system_prompt

log = logging.getLogger("te.agent")

_REQ_ID = re.compile(r"\bREQ-[A-Z0-9]{8}\b")
_AMOUNT = re.compile(r"(?:₹|Rs\.?|INR)\s?(\d[\d,]*(?:\.\d{1,2})?)|(\d[\d,]*(?:\.\d{1,2})?)\s?(?:rupees|rs\b)", re.I)
_URL = re.compile(r"https?://[^\s)>\]]+")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")

FALLBACK_UNAVAILABLE = "I'm having trouble thinking right now, so I couldn't finish that. Please try again in a moment."
FALLBACK_GUARD = ("I want to be careful not to tell you anything I can't back up. I couldn't verify the details I was about to "
                  "share, so please ask me again and I'll check the system.")
FALLBACK_LOOP = "I wasn't able to finish that in one go. Please say it again and I'll pick it up from where things stand."


@dataclass
class TurnResult:
    conversation_id: str
    reply: str
    requests: list[dict] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)
    options: list[dict] = field(default_factory=list)
    proposals: list[dict] = field(default_factory=list)
    message_id: str | None = None
    degraded: bool = False

    def as_dict(self) -> dict:
        return {"conversation_id": self.conversation_id, "reply": self.reply, "requests": self.requests,
                "actions": self.actions, "links": self.links, "options": self.options, "proposals": self.proposals, "message_id": self.message_id, "degraded": self.degraded}


def _norm_number(s: str) -> str:
    s = s.replace(",", "")
    try:
        f = float(s)
    except ValueError:
        return s
    return str(int(f)) if f == int(f) else str(f)


def _grounded_text(messages: list[dict]) -> str:
    """Everything the reply may legitimately draw numbers/IDs from: user messages and tool results."""
    parts: list[str] = []
    for m in messages:
        c = m["content"]
        if isinstance(c, str):
            if m["role"] == "user":
                parts.append(c)
            continue
        for b in c:
            if b.get("type") == "text" and m["role"] == "user":
                parts.append(b["text"])
            elif b.get("type") == "tool_result":
                parts.append(b["content"] if isinstance(b["content"], str) else json.dumps(b["content"]))
    return "\n".join(parts)


def ungrounded(reply: str, grounded: str) -> list[str]:
    """Return problems: request IDs or rupee amounts in the reply that no tool result or user message contains."""
    problems = []
    known_ids = set(_REQ_ID.findall(grounded))
    for rid in set(_REQ_ID.findall(reply)):
        if rid not in known_ids:
            problems.append(f"request id {rid}")
    for u in set(_URL.findall(reply)):
        if u.rstrip(".,;") not in grounded:
            problems.append(f"link {u[:60]}")
    known_numbers = {_norm_number(n) for n in _NUMBER.findall(grounded)}
    for m in _AMOUNT.finditer(reply):
        num = _norm_number(m.group(1) or m.group(2))
        if num not in known_numbers:
            problems.append(f"amount {num}")
    return problems


def _text_of(blocks: list[dict]) -> str:
    return "\n".join(b["text"] for b in blocks if b.get("type") == "text").strip()


class Orchestrator:
    def __init__(self, *, llm: LLM, registry: ToolRegistry, store: ConversationStore, homes, audit: AuditLog,
                 max_iterations: int = 8, usage_sink=None, memory=None):
        self._llm, self._registry, self._store, self._homes, self._audit = llm, registry, store, homes, audit
        self._max_iter = max_iterations
        self._memory = memory               # MemoryService: what Tez remembers about this household
        self._usage_sink = usage_sink      # async (feature, usage, user_id, ok); records what each model call cost. Never allowed to break a turn.

    async def _record(self, resp, principal, ok: bool = True) -> None:
        if self._usage_sink is None:
            return
        try:
            await self._usage_sink("tez_chat", getattr(resp, "usage", None), principal.customer_id, ok)
        except Exception:  # noqa: BLE001
            log.warning("usage tracking failed (ignored)")

    # ------------------------------------------------------------------ public
    async def run_turn(self, principal: Principal, *, text: str, conversation_id: str | None = None,
                 message_id: str | None = None, channel: str = "text", customer_name: str | None = None,
                 photos: list[dict] | None = None) -> TurnResult:
        text = (text or "").strip()
        if not text:
            raise DomainError("validation", "Message is empty.")
        if len(text) > 4000:
            raise DomainError("validation", "Message is too long (max 4000 characters).")

        conv = await self._store.open(principal, conversation_id, channel)
        cid = conv["_id"]
        if message_id and message_id in conv.get("processed", {}):
            return TurnResult(cid, **conv["processed"][message_id], message_id=message_id)
        if not await self._store.acquire(cid):
            raise DomainError("busy", "Tez is still replying to your previous message.")
        try:
            return await self._turn(principal, conv, text, message_id, channel, customer_name, photos or [])
        finally:
            await self._store.release(cid)

    # ------------------------------------------------------------------ internals
    async def _turn(self, principal, conv, text, message_id, channel, customer_name, photos=()) -> TurnResult:
        cid = conv["_id"]
        messages: list[dict] = conv["messages"]
        base_len = len(messages)
        self._append_user_text(messages, text)
        if photos:                                           # seen by the model this turn only; never stored (see _strip_images)
            cur = messages[-1]["content"]
            cur = [{"type": "text", "text": cur}] if isinstance(cur, str) else list(cur)
            messages[-1] = {"role": "user", "content": cur + [
                {"type": "image", "source": {"type": "base64", "media_type": p["media_type"], "data": p["data"]}} for p in photos[:3]]}
        conv["transcript"].append({"role": "user", "text": text, "at": now(), "channel": channel, **({"photos": len(photos[:3])} if photos else {})})

        homes = await self._homes.list_homes(principal)
        try:
            mem = await self._memory.prompt_block(principal) if self._memory else ""
        except Exception:  # noqa: BLE001 - memory must never break a turn
            mem = ""
        system = build_system_prompt(channel=channel, homes=homes, customer_name=customer_name, memory=mem)
        tools = self._registry.anthropic_schemas()
        actions: list[dict] = []
        cards: dict[str, dict] = {}
        links: dict[str, dict] = {}
        options: dict[str, dict] = {}
        proposals: dict[str, dict] = {}
        reply, degraded = "", False

        try:
            for _ in range(self._max_iter):
                resp = await self._llm.create(system=system, messages=window(messages), tools=tools)
                await self._record(resp, principal)
                messages.append({"role": "assistant", "content": resp.content})
                uses = [b for b in resp.content if b["type"] == "tool_use"]
                if not uses:
                    reply = _text_of(resp.content)
                    break
                results = []
                for u in uses:
                    out = await self._registry.execute(u["name"], u["input"], principal=principal, conversation_id=cid,
                                                 last_user_message=text)
                    actions.append(self._action_summary(u["name"], out))
                    self._collect_cards(out, cards)
                    self._collect_links(out, links)
                    self._collect_options(out, options)
                    self._collect_proposals(out, proposals)
                    results.append({"type": "tool_result", "tool_use_id": u["id"],
                                    "content": json.dumps(out, default=str, ensure_ascii=False),
                                    "is_error": not out["ok"]})
                messages.append({"role": "user", "content": results})
            else:
                reply, degraded = self._fallback(FALLBACK_LOOP, actions), True
        except LLMUnavailable as e:
            log.warning("LLM unavailable: %s", e)
            await self._audit.record(customer_id=principal.customer_id, actor="system", action="llm_unavailable",
                               outcome="error", conversation_id=cid, error=str(e))
            if not actions:
                del messages[base_len:]            # nothing happened: drop the unanswered message cleanly (photos go with it)
                conv["transcript"].pop()
                await self._store.save(conv)
                raise DomainError("llm_unavailable", FALLBACK_UNAVAILABLE) from e
            reply, degraded = self._fallback(FALLBACK_UNAVAILABLE, actions), True
        else:
            if reply and not degraded:
                reply = await self._enforce_grounding(principal, cid, system, messages, tools, reply)
            if not reply:
                reply, degraded = self._fallback("Sorry, I lost my words for a moment.", actions), True

        self._strip_images(messages)
        conv["transcript"].append({"role": "assistant", "text": reply, "at": now(), "channel": channel})
        payload = {"reply": reply, "requests": list(cards.values()), "actions": actions, "links": list(links.values()),
                   "options": list(options.values()), "proposals": list(proposals.values())}
        if message_id:
            conv["processed"][message_id] = payload
            while len(conv["processed"]) > 20:
                conv["processed"].pop(next(iter(conv["processed"])))
        await self._store.save(conv)
        return TurnResult(cid, reply, payload["requests"], actions, payload["links"], payload["options"], payload["proposals"], message_id, degraded)

    @staticmethod
    def _strip_images(messages: list[dict]) -> None:
        """Photos are large and private: keep only a note that they were shown, so history stays small and the pictures are not stored in the conversation."""
        for i, m in enumerate(messages):
            if m["role"] == "user" and isinstance(m["content"], list) and any(b.get("type") == "image" for b in m["content"]):
                n = sum(1 for b in m["content"] if b.get("type") == "image")
                messages[i] = {"role": "user", "content": [b for b in m["content"] if b.get("type") != "image"] + [{"type": "text", "text": f"[The customer attached {n} photo(s) with this message. You saw them then; they are not kept.]"}]}

    @staticmethod
    def _append_user_text(messages: list[dict], text: str) -> None:
        block = {"type": "text", "text": text}
        if messages and messages[-1]["role"] == "user":
            last = messages[-1]
            prev = [{"type": "text", "text": last["content"]}] if isinstance(last["content"], str) else list(last["content"])
            messages[-1] = {"role": "user", "content": prev + [block]}
        else:
            messages.append({"role": "user", "content": text})

    async def _enforce_grounding(self, principal, cid, system, messages, tools, reply) -> str:
        grounded = _grounded_text(messages)
        problems = ungrounded(reply, grounded)
        if not problems:
            return reply
        await self._audit.record(customer_id=principal.customer_id, actor="system", action="guard.ungrounded_reply",
                           outcome="rejected", conversation_id=cid, error="; ".join(problems))
        # One non-persisted retry asking the model to remove the unsupported specifics.
        correction = ("[system] Your draft contained details no tool result or customer message supports: "
                      + ", ".join(problems) + ". Rewrite the reply without them, stating only what tools returned.")
        try:
            resp = await self._llm.create(system=system, tools=tools, messages=window(messages) + [
                {"role": "assistant", "content": [{"type": "text", "text": reply}]},
                {"role": "user", "content": correction}])
        except LLMUnavailable:
            return FALLBACK_GUARD
        await self._record(resp, principal)
        fixed = _text_of(resp.content)
        if fixed and not [b for b in resp.content if b["type"] == "tool_use"] and not ungrounded(fixed, grounded):
            messages[-1] = {"role": "assistant", "content": [{"type": "text", "text": fixed}]}
            return fixed
        return FALLBACK_GUARD

    @staticmethod
    def _action_summary(name: str, out: dict) -> dict:
        a = {"tool": name, "ok": out["ok"]}
        if out["ok"]:
            d = out["data"]
            rid = d.get("request_id") or (d.get("request") or {}).get("request_id")
            if rid:
                a["request_id"] = rid
        else:
            a["error"] = out["error"]["code"]
        return a

    @staticmethod
    def _collect_cards(out: dict, cards: dict) -> None:
        if not out["ok"]:
            return
        d = out["data"]
        for r in ([d["request"]] if isinstance(d.get("request"), dict) else []) + \
                 ([d] if "request_id" in d and "status" in d and "status_label" in d else []):
            cards[r["request_id"]] = r

    @staticmethod
    def _collect_options(out: dict, options: dict) -> None:
        """Option cards come only from the stored, provenance-checked results of find_market_options."""
        if out["ok"] and isinstance(out["data"].get("options"), list):
            for o in out["data"]["options"]:
                if isinstance(o, dict) and o.get("option_id"):
                    options[o["option_id"]] = o

    @staticmethod
    def _collect_proposals(out: dict, proposals: dict) -> None:
        """Approval cards come only from stored proposals returned by propose_booking / propose_plan_change."""
        if out["ok"] and isinstance(out["data"].get("proposal"), dict) and out["data"]["proposal"].get("proposal_id"):
            p = out["data"]["proposal"]
            proposals[p["proposal_id"]] = p

    @staticmethod
    def _collect_links(out: dict, links: dict) -> None:
        """Booking links come only from tool results (the real services collection), never from model text."""
        if not out["ok"]:
            return
        for s in out["data"].get("services", []) if isinstance(out["data"].get("services"), list) else []:
            if s.get("book_link"):
                links[s["book_link"]] = {"label": f"Book {s['name']}", "href": s["book_link"]}
        for l in out["data"].get("links", []) if isinstance(out["data"].get("links"), list) else []:   # plan links from get_upgrade_options: app paths only
            if isinstance(l, dict) and str(l.get("href", "")).startswith("/membership/") and l.get("label"):
                links[l["href"]] = {"label": str(l["label"])[:60], "href": l["href"]}

    @staticmethod
    def _fallback(lead: str, actions: list[dict]) -> str:
        done = [a for a in actions if a["ok"] and a["tool"] in {"create_request", "update_request_details", "add_request_note",
                                                                "escalate_to_operations", "create_care_reminder"}]
        if not done:
            return lead
        ids = sorted({a["request_id"] for a in done if a.get("request_id")})
        tail = f" What did go through: {', '.join(a['tool'].replace('_', ' ') for a in done)}" + \
               (f" (request {', '.join(ids)})." if ids else ".")
        return lead + tail
