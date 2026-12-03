"""The scenario suite works (golden mode), photos reach the model for one turn only, problems flow through the warranty bridge."""
import pytest

from evals.run import run_scenario, _vendor_bridge
from evals.scenarios import SCENARIOS
from tests.te_support import make_env, text, tool  # noqa: F401

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("sc", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
async def test_golden_scenarios_pass(sc):
    assert await run_scenario(sc, live=False) == []


async def test_checks_catch_a_bad_run():
    sc = next(x for x in SCENARIOS if x["id"] == "saves_a_preference")
    fails = await run_scenario(dict(sc, golden=[[{"type": "text", "text": "Sure."}]]), live=False)
    assert fails and "remember_fact" in fails[0]


async def test_photo_is_seen_once_and_never_stored():
    env = await make_env()
    seen = []

    def spy(system, messages):
        seen.append([b.get("type") for m in messages for b in (m["content"] if isinstance(m["content"], list) else [])])
        return text("It looks like a leaking tap washer. I can't be certain from one photo.")
    env.script(spy)
    r = await env.say(env.u1, "What's wrong with this?", photos=[{"media_type": "image/jpeg", "data": "QUJD"}])
    assert "image" in seen[0] and "tap washer" in r.reply
    conv = await env.rt.store.latest(env.u1)
    blob = str(await env.db.te_conversations.find_one({"customer_id": env.u1.customer_id}))
    assert "QUJD" not in blob and "attached 1 photo" in blob
    assert conv["transcript"][0].get("photos") == 1


async def test_photo_conversation_follow_up_has_no_image_in_history():
    env = await make_env()
    seen = []
    def spy(system, messages):
        seen.append([b.get("type") for m in messages for b in (m["content"] if isinstance(m["content"], list) else [])])
        return text("ok")
    env.script(spy, spy)
    r = await env.say(env.u1, "see photo", photos=[{"media_type": "image/jpeg", "data": "QUJD"}])
    await env.say(env.u1, "and now?", conversation_id=r.conversation_id)
    assert "image" in seen[0] and "image" not in seen[1]


async def test_problem_tools_use_the_warranty_bridge_and_report_errors_plainly():
    env = await make_env()
    env.rt.registry._services.vendor = await _vendor_bridge()
    out = await env.tool(env.u1, "report_job_problem", {"lead_id": "L1abc"})
    assert out["ok"] and out["data"]["issues"][0]["code"] == "leak"
    out = await env.tool(env.u1, "report_job_problem", {"lead_id": "L1abc", "issue": "leak", "details": "still dripping"})
    assert out["data"]["tips"] == ["Close the valve"]
    out = await env.tool(env.u1, "answer_job_problem", {"lead_id": "L1abc", "fixed": False})
    assert out["ok"] is True
