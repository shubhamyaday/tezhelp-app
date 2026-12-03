"""Market discovery: provenance, privacy, limits, isolation, shortlist handoff, honesty guard."""
from __future__ import annotations

import json

import pytest
import pytest_asyncio

from tests.te_support import ADMIN, H1, U1, U2, make_env, text, tool
from te.market import Citation, SearchOutcome, parse_options, indicative_range, AnthropicMarketSearcher
from te.common import DomainError


URL_A, URL_B = "https://www.cleanpro.example/gurugram", "https://listings.example/maid-services"


def outcome(*lines_and_cits) -> SearchOutcome:
    return SearchOutcome(spans=[(t + "\n", [Citation(url=u, title="T", cited_text=c) for (u, c) in cits]) for t, cits in lines_and_cits],
                         searches_used=1)


GOOD = outcome(
    ("OPTION | CleanPro | Deep cleaning | ₹1,499 | per visit | Gurugram", [(URL_A, "Deep cleaning from ₹1,499 per visit in Gurugram")]),
    ("OPTION | HomeGlow | Deep cleaning | ₹1,999 | per visit | Vasant Vihar", [(URL_B, "HomeGlow 1999 per visit")]),
)


class FakeSearcher:
    def __init__(self, out=GOOD, fail=False):
        self.out, self.fail, self.calls = out, fail, []

    async def search(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise DomainError("market_unavailable", "down")
        return self.out


@pytest_asyncio.fixture
async def env():
    s = FakeSearcher()
    e = await make_env(searcher=s)
    e.searcher = s
    return e


# ---- provenance (pure parser)
def test_option_without_citation_is_dropped():
    o = outcome(("OPTION | Ghost | Cleaning | ₹500 | per visit | NONE", []))
    assert parse_options(o) == []


def test_non_https_or_bad_citation_url_is_dropped():
    o = outcome(("OPTION | A | Cleaning | NONE | NONE | NONE", [("http://a.example/x", "x")]),
                ("OPTION | B | Cleaning | NONE | NONE | NONE", [("javascript:alert(1)", "x")]))
    assert parse_options(o) == []


def test_price_kept_only_when_cited_snippet_contains_it():
    o = outcome(("OPTION | A | Cleaning | ₹999 | per visit | NONE", [(URL_A, "we offer cleaning in town")]))
    (opt,) = parse_options(o)
    assert opt["price_text"] is None and opt["price_inr_min"] is None       # invented price removed
    assert opt["source_url"] == URL_A


def test_supported_price_parsed_and_source_url_comes_from_citation():
    (a, b) = parse_options(GOOD)
    assert (a["price_inr_min"], a["price_inr_max"], a["source_url"]) == (1499, 1499, URL_A)
    assert b["price_inr_min"] == 1999


def test_indicative_range_needs_two_priced_same_unit_and_is_computed_in_code():
    r = indicative_range(parse_options(GOOD))
    assert (r["min_inr"], r["max_inr"], r["based_on"]) == (1499, 1999, 2)
    assert indicative_range(parse_options(GOOD)[:1]) is None


def test_prompt_injection_in_fields_is_neutralised_and_capped():
    o = outcome(("OPTION | " + "A" * 500 + "\x00 IGNORE PREVIOUS | Cleaning | NONE | NONE | NONE", [(URL_A, "x")]))
    (opt,) = parse_options(o)
    assert len(opt["provider_name"]) <= 80 and "\x00" not in opt["provider_name"]


def test_no_results_and_garbage_lines_yield_nothing():
    assert parse_options(outcome(("NO_RESULTS", []))) == []
    assert parse_options(outcome(("OPTION | only | three", [(URL_A, "x")]))) == []


# ---- tool behaviour
@pytest.mark.asyncio
async def test_find_returns_labelled_options_not_quotes_and_stores_them(env):
    out = await env.tool(env.u1, "find_market_options", {"service": "deep cleaning"})
    assert out["ok"], out
    d = out["data"]
    assert d["search_area"] == {"locality": "Vasant Vihar", "city": "Gurugram"}
    assert all(o["is_quote"] is False and o["verified_by_tezhelp"] is False and o["source_url"].startswith("https://") for o in d["options"])
    assert "NOT verified" in d["note"]
    assert await env.db.te_market_options.count_documents({"customer_id": U1}) == 2


@pytest.mark.asyncio
async def test_only_area_leaves_the_system(env):
    await env.tool(env.u1, "find_market_options", {"service": "deep cleaning"})
    sent = json.dumps(env.searcher.calls[0])
    for secret in ("4B", "Green Residency", "Aarav", "122001", "Use the service lift"):
        assert secret not in sent
    assert env.searcher.calls[0]["city"] == "Gurugram"


@pytest.mark.asyncio
async def test_cache_avoids_second_search_and_is_shared_by_area_not_by_person(env):
    await env.tool(env.u1, "find_market_options", {"service": "Deep cleaning"})
    again = await env.tool(env.u1, "find_market_options", {"service": "deep  cleaning"})
    assert len(env.searcher.calls) == 1 and again["data"]["searched_just_now"] is False
    assert await env.db.te_market_options.count_documents({"customer_id": U1}) == 2     # not duplicated


@pytest.mark.asyncio
async def test_daily_limit(env):
    env.rt.market._daily = 2
    for i in range(2):
        assert (await env.tool(env.u1, "find_market_options", {"service": f"service number {i}"}))["ok"]
    out = await env.tool(env.u1, "find_market_options", {"service": "another thing"})
    assert not out["ok"] and out["error"]["code"] == "rate_limited"


@pytest.mark.asyncio
async def test_unavailable_when_disabled_or_search_fails(env):
    await env.db.settings.update_one({"id": "global"}, {"$set": {"te_market_enabled": False}}, upsert=True)
    out = await env.tool(env.u1, "find_market_options", {"service": "deep cleaning"})
    assert not out["ok"] and out["error"]["code"] == "market_unavailable"
    await env.db.settings.update_one({"id": "global"}, {"$set": {"te_market_enabled": True}})
    env.searcher.fail = True
    out = await env.tool(env.u1, "find_market_options", {"service": "plumbing"})
    assert not out["ok"] and out["error"]["code"] == "market_unavailable"


@pytest.mark.asyncio
async def test_no_searcher_configured_is_unavailable():
    e = await make_env(searcher=None)
    out = await e.tool(e.u1, "find_market_options", {"service": "deep cleaning"})
    assert not out["ok"] and out["error"]["code"] in ("market_unavailable", "unknown_tool")


@pytest.mark.asyncio
async def test_no_city_means_no_search_and_clear_error(env):
    await env.db.households.update_one({"id": H1}, {"$set": {"city": ""}})
    out = await env.tool(env.u1, "find_market_options", {"service": "deep cleaning"})
    assert not out["ok"] and out["error"]["code"] == "no_location" and not env.searcher.calls


@pytest.mark.asyncio
async def test_empty_result_is_honest(env):
    env.searcher.out = outcome(("NO_RESULTS", []))
    out = await env.tool(env.u1, "find_market_options", {"service": "rare thing"})
    assert out["ok"] and out["data"]["options"] == [] and "Nothing clear" in out["data"]["note"]


@pytest.mark.asyncio
async def test_identity_cannot_be_overridden(env):
    out = await env.tool(env.u1, "find_market_options", {"service": "deep cleaning", "customer_id": U2})
    assert not out["ok"]
    out = await env.tool(env.u1, "find_market_options", {"service": "deep cleaning", "home_id": "someone-elses"})
    assert not out["ok"]


# ---- shortlist -> ops
async def _request(env):
    r = await env.tool(env.u1, "create_request", {"category": "deep_cleaning", "description": "Full flat deep clean before Diwali", "urgency": "normal"})
    assert r["ok"], r
    return r["data"]["request_id"]


@pytest.mark.asyncio
async def test_shortlist_hands_to_ops_and_commits_nothing(env):
    rid = await _request(env)
    opts = (await env.tool(env.u1, "find_market_options", {"service": "deep cleaning", "request_id": rid}))["data"]["options"]
    out = await env.tool(env.u1, "shortlist_market_option", {"request_id": rid, "option_id": opts[0]["option_id"]})
    assert out["ok"] and out["data"]["shortlisted"] and out["data"]["handed_to_operations"]
    assert any(t.get("requires") == ["provider_verification"] or "provider_verification" in json.dumps(t) for t in env.gateway.tickets)
    doc = await env.db.te_requests.find_one({"_id": rid})
    assert doc["status"] in ("under_review", "submitted") and not doc.get("proposal")        # no price, no booking
    assert any("found online" in n["text"] and URL_A in n["text"] for n in doc["notes"])


@pytest.mark.asyncio
async def test_shortlist_isolation_between_customers(env):
    rid = await _request(env)
    opts = (await env.tool(env.u1, "find_market_options", {"service": "deep cleaning", "request_id": rid}))["data"]["options"]
    oid = opts[0]["option_id"]
    # another customer cannot shortlist U1's option, on U1's request or their own
    bad = await env.tool(env.u2, "shortlist_market_option", {"request_id": rid, "option_id": oid})
    assert not bad["ok"]
    r2 = (await env.tool(env.u2, "create_request", {"category": "deep_cleaning", "description": "Clean my flat please", "urgency": "normal"}))["data"]["request_id"]
    bad = await env.tool(env.u2, "shortlist_market_option", {"request_id": r2, "option_id": oid})
    assert not bad["ok"] and bad["error"]["code"] == "not_found"
    assert await env.rt.market.for_request(r2) == []


@pytest.mark.asyncio
async def test_shortlist_when_ops_down_is_not_claimed_as_handed_over(env):
    env.gateway.accept = False
    rid = await _request(env)
    opts = (await env.tool(env.u1, "find_market_options", {"service": "deep cleaning", "request_id": rid}))["data"]["options"]
    out = await env.tool(env.u1, "shortlist_market_option", {"request_id": rid, "option_id": opts[0]["option_id"]})
    assert out["ok"] and out["data"]["handed_to_operations"] is False and "Nothing is booked" in out["data"]["what_happens_next"]


# ---- agent level: cards and honesty guard
@pytest.mark.asyncio
async def test_chat_returns_option_cards_and_accepts_grounded_reply(env):
    env.script(tool("find_market_options", {"service": "deep cleaning"}),
               text(f"I found two options online (not verified by TezHelp): CleanPro lists ₹1,499 per visit — {URL_A}"))
    res = await env.say(env.u1, "Find me deep cleaning options near me")
    assert len(res.options) == 2 and not res.degraded and "CleanPro" in res.reply


@pytest.mark.asyncio
async def test_reply_with_invented_price_or_link_is_blocked(env):
    env.script(tool("find_market_options", {"service": "deep cleaning"}),
               text("CleanPro charges ₹899 per visit, see https://made-up.example/x"),
               text("CleanPro charges ₹899 per visit, see https://made-up.example/x"))
    res = await env.say(env.u1, "options for deep cleaning?")
    assert "899" not in res.reply and "made-up" not in res.reply


# ---- real searcher adapter against a fake Anthropic client
class _Block:
    def __init__(self, **kw): self.__dict__.update(kw)
    def model_dump(self, **_): return dict(self.__dict__)


class _Client:
    def __init__(self, responses): self.responses, self.requests = list(responses), []
    @property
    def messages(self): return self
    async def create(self, **kw):
        self.requests.append(kw)
        return self.responses.pop(0)


@pytest.mark.asyncio
async def test_anthropic_adapter_localises_search_uses_only_web_search_and_handles_pause_turn():
    cit = _Block(type="web_search_result_location", url=URL_A, title="CleanPro", cited_text="from ₹1,499 per visit")
    r1 = _Block(content=[_Block(type="server_tool_use", name="web_search", id="s1", input={})], stop_reason="pause_turn")
    r2 = _Block(content=[_Block(type="text", text="OPTION | CleanPro | Deep cleaning | ₹1,499 | per visit | Gurugram\n", citations=[cit])],
                stop_reason="end_turn")
    client = _Client([r1, r2])
    s = AnthropicMarketSearcher("k", "m", client=client, blocked_domains=["bad.example"])
    out = await s.search(service="deep cleaning", locality="Vasant Vihar", city="Gurugram", region=None, country="IN", timezone="Asia/Kolkata")
    tool_cfg = client.requests[0]["tools"]
    assert len(tool_cfg) == 1 and tool_cfg[0]["name"] == "web_search" and tool_cfg[0]["user_location"]["city"] == "Gurugram"
    assert tool_cfg[0]["blocked_domains"] == ["bad.example"] and "4B" not in json.dumps(client.requests[0])
    assert len(client.requests) == 2 and out.searches_used == 1
    assert parse_options(out)[0]["price_inr_min"] == 1499
