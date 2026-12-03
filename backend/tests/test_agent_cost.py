"""Agent (Claude) credit tracking: recorded per call, priced from editable rates, counted as an operating expense on the Overview."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import types

import pytest
import pytest_asyncio
from mongomock_motor import AsyncMongoMockClient

import agent_cost as AC
import core
import finance as F
import llm
import partner_pay as PP
import revenue as R
import vendor_money as M
import vendors as V

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}


@pytest_asyncio.fixture
async def d():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, F, R, M, V, PP, AC):
        m.db = d
    await d.users.insert_many([{"id": "c1", "name": "Asha", "role": "customer"}, {"id": "c2", "name": "Ravi", "role": "customer"}, {"id": "c3", "name": "Meera", "role": "customer"}])
    return d


async def test_llm_note_records_tokens_and_cost(d, monkeypatch):
    class FakeClient:
        def __init__(self, **kw): pass
        class messages:
            @staticmethod
            async def create(**kw):
                return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="ok")], usage=types.SimpleNamespace(input_tokens=1000, output_tokens=200))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    import anthropic
    monkeypatch.setattr(anthropic, "AsyncAnthropic", FakeClient)
    assert await llm.note("s", "f", feature="warranty", user_id="c1") == "ok"
    row = await d.agent_usage.find_one({})
    assert row["input_tokens"] == 1000 and row["output_tokens"] == 200 and row["feature"] == "warranty" and row["user_id"] == "c1"


async def test_failed_call_is_counted_but_costs_nothing(d, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    import anthropic
    class Boom:
        def __init__(self, **kw): pass
        class messages:
            @staticmethod
            async def create(**kw): raise RuntimeError("down")
    monkeypatch.setattr(anthropic, "AsyncAnthropic", Boom)
    assert await llm.note("s", "f", user_id="c1") is None
    s = await AC.summary(core.today_ist(), core.today_ist())
    assert s["failed_calls"] == 1 and s["calls"] == 0 and s["cost_inr"] == 0


async def test_summary_averages_and_rate_change_reprices_history(d):
    for uid_, n in (("c1", 2), ("c2", 1)):
        for _ in range(n):
            await AC.record("extra_work", "m", 1_000_000, 0, uid_)          # 1M input tokens each
    t = core.today_ist()
    s = await AC.summary(t, t, orders=3, net_revenue=1000)
    assert s["calls"] == 3 and s["users"] == 2 and s["cost_inr"] == 255.0       # 3 x $1 x 85
    assert s["avg_per_user"] == 127.5 and s["avg_per_customer"] == 85.0 and s["avg_per_order"] == 85.0 and s["pct_of_revenue"] == 25.5
    assert s["top_users"][0]["name"] == "Asha" and s["by_feature"][0]["calls"] == 3
    await AC.save_rates(AC.RatesIn(input_usd_per_mtok=2, output_usd_per_mtok=5, usd_inr=90), ADMIN)
    assert (await AC.summary(t, t))["cost_inr"] == 540.0


async def test_agent_cost_is_part_of_operating_expense_everywhere(d):
    base = await F.overview("month", ADMIN)
    await AC.record("warranty", "m", 1_000_000, 0, "c1")                    # Rs 85
    o = await F.overview("month", ADMIN)
    assert o["agent"]["cost_inr"] == 85
    assert round(o["costs"]["operating"] - base["costs"]["operating"], 2) == 85
    assert any(c["category"] == "agent" and c["amount"] == 85 for c in o["costs"]["by_category"])
    assert round(base["profit"]["operating_profit"] - o["profit"]["operating_profit"], 2) == 85
    assert o["projection"]["agent_credits"] >= 85 and o["cash"]["out"] - base["cash"]["out"] == 85
    ex = await F.list_expenses(None, ADMIN)
    assert ex["agent_credits"] == 85 and any(c.get("auto") for c in ex["by_category"])
