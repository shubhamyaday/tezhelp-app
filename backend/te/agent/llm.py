"""LLM boundary. The orchestrator only talks to `LLM`, so tests can script it and the model can be swapped."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class LLMUnavailable(Exception):
    pass


@dataclass
class LLMResponse:
    content: list[dict]          # [{"type":"text","text":...}, {"type":"tool_use","id","name","input"}]
    stop_reason: str


class LLM(Protocol):
    async def create(self, *, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse: ...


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
        try:
            resp = await self._client.messages.create(
                model=self._model, max_tokens=self._max_tokens,
                system=[{"type": "text", "text": system}], tools=tools, messages=messages)
        except anthropic.APIError as e:
            raise LLMUnavailable(e.__class__.__name__) from e
        blocks: list[dict] = []
        for b in resp.content:
            if b.type == "text":
                blocks.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                blocks.append({"type": "tool_use", "id": b.id, "name": b.name, "input": dict(b.input)})
        return LLMResponse(blocks, resp.stop_reason or "")
