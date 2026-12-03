"""Tez prompt caching and cost tracking: cache markers go on the right blocks without touching stored history, and every Tez call's tokens
(including cache reads/writes, priced per model) land in the agent cost tracker."""
from __future__ import annotations

import copy
import types

import pytest

from tests.te_support import U1, LLMResponse, make_env, text, tool, ScriptedLLM  # noqa: F401  (te_support sets the env vars)
from te.agent.llm import AnthropicLLM, with_cache_markers
from te.runtime import _usage_sink

import agent_cost as AC

pytestmark = pytest.mark.asyncio
EPH = {"type": "ephemeral"}


async def test_markers_go_on_system_and_last_block_only_and_do_not_mutate_history():
    msgs = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": [{"type": "text", "text": "hello"}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "{}"}, {"type": "tool_result", "tool_use_id": "t2", "content": "{}"}]}]
    before = copy.deepcopy(msgs)
    system, out = with_cache_markers("SYS", msgs)
    assert system == [{"type": "text", "text": "SYS", "cache_control": EPH}]
    assert msgs == before                                                        # stored conversation untouched
    assert "cache_control" not in out[0] and "cache_control" not in str(out[1])
    assert out[2]["content"][-1]["cache_control"] == EPH and "cache_control" not in out[2]["content"][0]


async def test_string_content_is_wrapped_and_empty_history_is_safe():
    _, out = with_cache_markers("S", [{"role": "user", "content": "hello"}])
    assert out == [{"role": "user", "content": [{"type": "text", "text": "hello", "cache_control": EPH}]}]
    assert with_cache_markers("S", [])[1] == []


async def test_anthropic_llm_sends_markers_and_returns_usage():
    seen = {}

    class Client:
        class messages:
            @staticmethod
            async def create(**kw):
                seen.update(kw)
                u = types.SimpleNamespace(input_tokens=120, output_tokens=40, cache_creation_input_tokens=3000, cache_read_input_tokens=9000)
                return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="done")], stop_reason="end_turn", usage=u)

    llm = AnthropicLLM("k", "claude-sonnet-5-5", 1024, client=Client())
    resp = await llm.create(system="SYS", messages=[{"role": "user", "content": "hi"}],
                            tools=[{"name": "a", "input_schema": {}}, {"name": "b", "input_schema": {}}])
    assert seen["system"][0]["cache_control"] == EPH and seen["tools"][-1]["cache_control"] == EPH
    assert seen["messages"][-1]["content"][-1]["cache_control"] == EPH
    assert resp.usage == {"model": "claude-sonnet-5-5", "input_tokens": 120, "output_tokens": 40, "cache_write_tokens": 3000, "cache_read_tokens": 9000}


class UsageLLM(ScriptedLLM):
    async def create(self, **kw):
        r = await super().create(**kw)
        r.usage = {"model": "claude-sonnet-5-5", "input_tokens": 1_000_000, "output_tokens": 0, "cache_write_tokens": 0, "cache_read_tokens": 0}
        return r


async def test_tez_turn_records_each_call_and_prices_it_as_the_main_model():
    env = await make_env()
    AC.db = env.db
    from te.agent.orchestrator import Orchestrator
    llm = UsageLLM(tool("list_my_homes", {}), text("You have homes on file."))
    env.rt.orchestrator = Orchestrator(llm=llm, registry=env.rt.registry, store=env.rt.store, homes=env.rt.homes, audit=env.rt.audit,
                                       max_iterations=8, usage_sink=_usage_sink(env.db))
    await env.say(env.u1, "what homes do I have?")
    rows = await env.db.agent_usage.find({}).to_list(10)
    assert len(rows) == 2 and {r["feature"] for r in rows} == {"tez_chat"} and all(r["user_id"] == U1 for r in rows)
    r = await AC.rates()
    assert round(sum(AC.row_cost(x, r) for x in rows), 2) == round(2 * 3.0 * 85, 2)     # 2 calls x 1M input x $3 x Rs 85


async def test_a_failing_sink_never_breaks_a_turn():
    env = await make_env()
    from te.agent.orchestrator import Orchestrator

    async def boom(*a, **k):
        raise RuntimeError("db down")
    llm = UsageLLM(text("Hello."))
    env.rt.orchestrator = Orchestrator(llm=llm, registry=env.rt.registry, store=env.rt.store, homes=env.rt.homes, audit=env.rt.audit,
                                       max_iterations=8, usage_sink=boom)
    res = await env.say(env.u1, "hi")
    assert "Hello" in res.reply


async def test_cache_tokens_are_priced_and_models_use_their_own_rates():
    r = dict(AC.DEFAULT_RATES)
    # main model: 1M fresh input, 1M cache write (1.25x), 1M cache read (0.1x), 1M output = 3 + 3.75 + 0.3 + 15 = $22.05
    assert round(AC.cost_inr(1_000_000, 1_000_000, r, 1_000_000, 1_000_000, "claude-sonnet-5-5") / 85, 4) == 22.05
    # small model and legacy rows (no model) use the small rates: 1 + 5 = $6
    assert round(AC.cost_inr(1_000_000, 1_000_000, r, model="claude-haiku-5-5") / 85, 4) == 6.0
    assert round(AC.cost_inr(1_000_000, 1_000_000, r) / 85, 4) == 6.0


async def test_summary_reports_cache_hit_rate():
    env = await make_env()
    AC.db = env.db
    await AC.record("tez_chat", "claude-sonnet-5-5", 100_000, 1000, "u1", cache_write=100_000, cache_read=800_000)
    from datetime import date
    s = await AC.summary(date(2000, 1, 1), date(2100, 1, 1))
    assert s["cache_read_tokens"] == 800_000 and s["cache_write_tokens"] == 100_000 and s["cache_hit_pct"] == 80.0
    assert s["by_feature"][0]["label"] == "Tez chat agent"
