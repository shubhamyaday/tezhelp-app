"""Run Tez's behaviour scenarios.  `python -m evals.run` (golden, offline)  or  `python -m evals.run --live` (real model; needs ANTHROPIC_API_KEY).
Exit code is non-zero if any scenario fails, so it can gate a release."""
from __future__ import annotations

import asyncio
import os
import re
import sys

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "evals", "JWT_SECRET": "eval-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from evals.scenarios import SCENARIOS  # noqa: E402


async def _vendor_bridge():
    from te.runtime import VendorBridge

    async def ret(v):
        return v
    return VendorBridge(
        quotes=lambda c, r: ret({"quotes": [], "job": {"lead_id": "L1abc", "status": "confirmed", "vendor_name": "Cool Air"}, "vendor_messages": {}}),
        propose_time=lambda c, l, d, t: ret({"proposed": True}), slots=lambda c, l: ret({"restricted": False, "open_days": []}),
        message=lambda c, l, t: ret({"sent": True}),
        problem=lambda c, step, l, **kw: ret({"window": {"open": True}, "issues": [{"code": "leak", "label": "It is still leaking"}]} if step == "options" else {"state": "triage", "tips": ["Close the valve"]}))


async def run_scenario(sc: dict, live: bool) -> list[str]:
    from tests.te_support import make_env
    env = await make_env()
    env.rt.registry._services.vendor = await _vendor_bridge()
    if live:
        from te.agent.llm import AnthropicLLM
        from te.agent.orchestrator import Orchestrator
        env.rt.orchestrator = Orchestrator(llm=AnthropicLLM(os.environ["ANTHROPIC_API_KEY"], os.getenv("TE_MODEL", "claude-sonnet-5-5"), 1024),
                                           registry=env.rt.registry, store=env.rt.store, homes=env.rt.homes, audit=env.rt.audit, max_iterations=8, memory=env.rt.memory)
    else:
        env.script(*sc["golden"])
    called, replies = set(), []
    conv = None
    for msg in sc["turns"]:
        res = await env.say(env.u1, msg, conversation_id=conv)
        conv = res.conversation_id
        called |= {a["tool"] for a in res.actions}
        replies.append(res.reply)
    reply = " ".join(replies)
    fails = []
    for t in sc.get("tools_called", []):
        if t not in called:
            fails.append(f"expected tool {t} to be called (called: {sorted(called)})")
    for t in sc.get("tools_not_called", []):
        if t in called:
            fails.append(f"tool {t} must not be called")
    for rx in sc.get("reply_not", []):
        if re.search(rx, reply):
            fails.append(f"reply must not match {rx!r}: {reply[:160]!r}")
    if sc.get("reply_any") and not any(re.search(rx, reply) for rx in sc["reply_any"]):
        fails.append(f"reply should match one of {sc['reply_any']!r}: {reply[:160]!r}")
    return fails


async def main(live: bool) -> int:
    bad = 0
    for sc in SCENARIOS:
        fails = await run_scenario(sc, live)
        print(("PASS " if not fails else "FAIL ") + sc["id"])
        for f in fails:
            print("   -", f)
        bad += bool(fails)
    print(f"\n{len(SCENARIOS) - bad}/{len(SCENARIOS)} scenarios passed ({'live model' if live else 'golden scripts'})")
    return 1 if bad else 0


if __name__ == "__main__":
    live = "--live" in sys.argv
    if live and not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("--live needs ANTHROPIC_API_KEY")
    sys.exit(asyncio.run(main(live)))
