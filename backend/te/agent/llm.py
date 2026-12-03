"""LLM boundary. The orchestrator only talks to `LLM`, so tests can script it and the model can be swapped."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol


class LLMUnavailable(Exception):
    pass


@dataclass
class LLMResponse:
    content: list[dict]          # [{"type":"text","text":...}, {"type":"tool_use","id","name","input"}]
    stop_reason: str
    usage: Optional[dict] = None  # {"model", "input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens"}; None for scripted LLMs


class LLM(Protocol):
    async def create(self, *, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse: ...


def with_cache_markers(system: str, messages: list[dict]) -> tuple[list[dict], list[dict]]:
    """Prompt caching. Order on the wire is tools, then system, then messages, and a cache marker caches everything before it.
    One marker on the system block caches the tools and the system prompt; one on the last message block caches the conversation so far, so each
    step of a tool loop only pays full price for what is new. Returns copies: the stored conversation is never touched."""
    system_blocks = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    if not messages:
        return system_blocks, messages
    last = messages[-1]
    content = last["content"]
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else [dict(b) for b in content]
    if not blocks:
        return system_blocks, messages
    blocks[-1]["cache_control"] = {"type": "ephemeral"}
    return system_blocks, messages[:-1] + [{**last, "content": blocks}]


def usage_of(resp, model: str) -> dict:
    u = getattr(resp, "usage", None)
    g = lambda k: int(getattr(u, k, 0) or 0)  # noqa: E731
    return {"model": model, "input_tokens": g("input_tokens"), "output_tokens": g("output_tokens"),
            "cache_write_tokens": g("cache_creation_input_tokens"), "cache_read_tokens": g("cache_read_input_tokens")}


class AnthropicLLM:
    def __init__(self, api_key: str, model: str, max_tokens: int, client=None):
        if client is None:
            if not api_key:
                raise RuntimeError("ANTHROPIC_API_KEY is not configured")
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=2, timeout=45.0)
        self._client, self._model, self._max_tokens = client, model, max_tokens

    async def create(self, *, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        import anthropic
        tools = [dict(t) for t in tools]
        if tools:
            tools[-1]["cache_control"] = {"type": "ephemeral"}   # cache the stable tools prefix
        system_blocks, messages = with_cache_markers(system, messages)
        try:
            resp = await self._client.messages.create(
                model=self._model, max_tokens=self._max_tokens,
                system=system_blocks, tools=tools, messages=messages)
        except anthropic.APIError as e:
            raise LLMUnavailable(e.__class__.__name__) from e
        blocks: list[dict] = []
        for b in resp.content:
            if b.type == "text":
                blocks.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                blocks.append({"type": "tool_use", "id": b.id, "name": b.name, "input": dict(b.input)})
        return LLMResponse(blocks, resp.stop_reason or "", usage_of(resp, self._model))
