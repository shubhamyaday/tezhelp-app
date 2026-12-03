"""Optional short notes written by Claude. Everything here is an add-on: with no ANTHROPIC_API_KEY, or on any error or timeout, it returns None
and the app shows its fixed rules instead. It never decides prices, verdicts or who gets a visit."""
import asyncio
import logging
import os
from typing import Optional

log = logging.getLogger("tez.llm")
MODEL = os.environ.get("TEZ_NOTE_MODEL", "claude-haiku-5-5")
TIMEOUT = 8.0


async def note(system: str, facts: str, max_tokens: int = 160, feature: str = "other", user_id: Optional[str] = None) -> Optional[str]:
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return None
    try:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=key, timeout=TIMEOUT)
        r = await asyncio.wait_for(client.messages.create(model=MODEL, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": facts}]), TIMEOUT + 2)
        await _track(feature, r, user_id)
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
        return text[:500] or None
    except Exception as e:  # noqa: BLE001
        log.warning(f"note failed (ignored): {e}")
        await _track(feature, None, user_id)
        return None


async def _track(feature: str, resp, user_id) -> None:
    """Record what this call cost (tokens). See agent_cost.py. Never raises."""
    try:
        try:
            from backend import agent_cost
        except ModuleNotFoundError:
            import agent_cost
        u = getattr(resp, "usage", None)
        await agent_cost.record(feature, MODEL, getattr(u, "input_tokens", 0) or 0, getattr(u, "output_tokens", 0) or 0, user_id, ok=resp is not None)
    except Exception:  # noqa: BLE001
        pass


EXTRA_SYSTEM = ("You are Tez, TezHelp's assistant for a home-services customer in India. A provider has asked for extra paid work during a job. "
                "In at most two plain sentences, help the customer judge it using ONLY the facts given: what the extra is, its price against the original job, and whether similar extras usually cost less. "
                "Be neutral. Never tell the customer to accept or decline, never invent prices or technical claims, no markdown.")
TIP_SYSTEM = ("You are Tez, TezHelp's assistant. A customer reports a problem within 24 hours of a home-service job. "
              "Give ONE extra safe, practical thing they can check themselves in one sentence, based on the problem described. "
              "Never suggest opening electrical panels, gas lines, sealed appliances or anything unsafe. If the description suggests danger (burning smell, sparks, gas, flooding), say to switch off at the mains and wait for the provider. No markdown.")
