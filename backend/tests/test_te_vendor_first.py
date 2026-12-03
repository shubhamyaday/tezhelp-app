"""Tez works only with in-house services and verified onboarded vendors: no web search, vendors asked automatically."""
import pytest
from tests.te_support import make_env  # noqa: F401
from te.runtime import VendorBridge
from te.catalogue import ServiceCatalogue

pytestmark = pytest.mark.asyncio


async def _env(vendor_cats, dispatched):
    env = await make_env()
    async def vf():
        return [{"category": c, "name": c.replace("_", " ").title()} for c in vendor_cats]
    async def df(rid):
        dispatched.append(rid)
        return 3
    env.rt.catalogue._vendors = vf
    env.rt.requests.vendor_dispatch = df
    env.rt.registry._services.vendor = VendorBridge(
        quotes=lambda cid, rid: _ret({"quotes": [{"lead_id": "L1", "price_inr": 900}], "recommended_lead_id": "L1"}),
        propose_time=lambda cid, lid, d, t: _ret({"proposed": True, "visit": {"date": d, "time": t}}))
    return env


async def _ret(v):
    return v


async def test_no_web_tools_exist():
    env = await make_env()
    assert not {"find_market_options", "shortlist_market_option"} & set(env.rt.registry.names())


async def test_vendor_category_is_offered_and_auto_dispatched():
    sent = []
    env = await _env(["geyser_repair"], sent)
    cat = await env.tool(env.u1, "get_service_catalogue", {"query": "geyser repair"})
    assert any(e.get("fulfilment") == "vendor_network" for e in cat["data"]["services"]) or "vendor_network" in str(cat)
    out = await env.tool(env.u1, "create_request", {"category": "geyser_repair", "description": "Geyser not heating, need repair"})
    assert out["ok"] and out["data"]["vendors_asked_for_quotes"] == 3 and len(sent) == 1
    assert out["data"]["exploratory"] is False


async def test_unlisted_service_is_not_dispatched():
    sent = []
    env = await _env(["geyser_repair"], sent)
    out = await env.tool(env.u1, "create_request", {"category": "yacht_polishing", "description": "Polish my yacht please"})
    assert out["ok"] and out["data"]["vendors_asked_for_quotes"] == 0 and not sent and out["data"]["exploratory"] is True


async def test_quotes_and_visit_time_tools():
    env = await _env(["geyser_repair"], [])
    q = await env.tool(env.u1, "get_vendor_quotes", {"request_id": "REQ-ABCDEFGH"})
    assert q["ok"] and q["data"]["recommended_lead_id"] == "L1"
    t = await env.tool(env.u1, "propose_visit_time", {"lead_id": "L1abc", "visit_date": "2026-12-10", "time": "10:00"})
    assert t["ok"] and t["data"]["proposed"] is True
