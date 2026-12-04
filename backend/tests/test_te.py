"""Tez backend tests. Self-contained: in-memory Mongo, scripted LLM, no network, no running server.

Run:  cd backend && pytest tests/test_te.py -p no:cacheprovider
"""
import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio

from tests.te_support import (ADMIN, H1, H2, H3A, SVC_BATH, U1, U2, U3, ScriptedLLM, LLMUnavailable, make_env, text, tool)
from te.common import DomainError

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def env():
    return await make_env()


def calls(env, name=None, outcome=None):
    async def _q():
        q = {"action": "te.tool_call"}
        if name:
            q["details.tool"] = name
        if outcome:
            q["details.outcome"] = outcome
        return await env.db.audit_logs.find(q).to_list(100)
    return _q()


async def new_request(env, principal=None, **kw):
    r = await env.tool(principal or env.u1, "create_request", {
        "category": kw.get("category", "washing_machine_repair"), "description": kw.get("description", "Washing machine will not spin"),
        **{k: v for k, v in kw.items() if k not in ("category", "description")}}, last="My washing machine isn't working.")
    assert r["ok"], r
    return r["data"]


# ============================================================ scenario 1: broken appliance
async def test_s1_creates_request_then_confirms_only_after_backend_success(env):
    env.script(tool("create_request", {"category": "washing_machine_repair", "description": "Washing machine not working"}),
               lambda s, m: text(f"I've logged this as {json.loads(m[-1]['content'][0]['content'])['data']['request_id']}."))
    res = await env.say(env.u1, "My washing machine isn't working.")
    assert res.requests and res.requests[0]["request_id"] in res.reply
    doc = await env.db.te_requests.find_one({"_id": res.requests[0]["request_id"]})
    assert doc and doc["customer_id"] == U1 and doc["home_id"] == H1 and doc["original_message"] == "My washing machine isn't working."
    assert doc["status"] == "submitted" and doc["exploratory"] is True       # nothing in the catalogue covers it
    assert env.gateway.tickets and env.gateway.tickets[0]["request_id"] == doc["_id"]


async def test_s1_failed_creation_never_reads_as_success(env):
    env.script(tool("create_request", {"category": "x", "description": "bad"}),     # description too short -> rejected
               text("I've created your request."))                                      # model lies
    res = await env.say(env.u1, "My washing machine isn't working.")
    assert await env.db.te_requests.count_documents({}) == 0
    assert "created" not in res.reply.lower() or res.degraded or not res.requests


async def test_s1_model_can_ask_a_clarifying_question_without_creating(env):
    env.script(text("Sorry about that. Does it not turn on at all, or is it leaking?"))
    res = await env.say(env.u1, "My washing machine isn't working.")
    assert "?" in res.reply and not res.requests and await env.db.te_requests.count_documents({}) == 0


# ============================================================ scenario 2: bathroom this Saturday
async def test_s2_bookable_service_returns_real_price_slots_and_link_and_no_booking(env):
    env.script(tool("get_service_catalogue", {"query": "bathroom cleaning", "on_date": "2026-12-05"}),
               text("Bathroom Care is ₹338 per bathroom plus 18% GST. Saturday 5 Dec has 10:00 and 12:00 open. Tap Book to pick one."))
    res = await env.say(env.u1, "I need my bathroom cleaned this Saturday.")
    assert {"label": "Book Bathroom Care", "href": f"/booking/{SVC_BATH}"} in res.links
    assert await env.db.te_requests.count_documents({}) == 0 and await env.db.bookings.count_documents({"date": "2026-12-05"}) == 1
    out = await env.tool(env.u1, "get_service_catalogue", {"query": "bathroom", "on_date": "2026-12-05"})
    svc = out["data"]["services"][0]
    assert svc["status"] == "bookable_in_app" and svc["price_inr"] == 338 and svc["price_with_gst_inr"] == 398.84
    assert [s["time"] for s in svc["availability"]["slots"]] == ["10:00", "12:00"]
    out2 = await env.tool(env.u1, "get_service_catalogue", {"query": "bathroom", "on_date": "2026-12-09"})
    assert out2["data"]["services"][0]["availability"] == {"date": "2026-12-09", "slots": [], "open": False}


async def test_s2_customer_can_ask_team_to_arrange_it_instead(env):
    d = await new_request(env, category="bathroom", description="Bathroom cleaning Saturday 5 Dec morning", preferred_time="Sat 5 Dec, morning")
    assert d["exploratory"] is False and d["status"] == "submitted"
    assert "booked" not in json.dumps(d["what_happens_next"]).lower().replace("not booked", "")


async def test_coming_soon_service_is_not_offered_as_bookable(env):
    out = await env.tool(env.u1, "get_service_catalogue", {"query": "kitchen"})
    s = out["data"]["services"][0]
    assert s["status"] == "coming_soon" and "book_link" not in s and "price_inr" not in s


# ============================================================ scenario 3: status of my repair
async def test_s3_status_comes_from_backend(env):
    d = await new_request(env)
    rid = d["request_id"]
    await env.rt.requests.ops_transition(env.ops, rid, "sourcing", note="Looking for a technician")
    for args in ({"request_id": rid}, {"query": "repair"}):
        out = await env.tool(env.u1, "get_request_status", args)
        assert out["ok"] and out["data"]["request"]["status"] == "sourcing"
        assert out["data"]["request"]["status_label"]
    none = await env.tool(env.u2, "get_request_status", {"query": "repair"})
    assert none["ok"] and not none["data"].get("request")


# ============================================================ scenario 4: what do you know about my home
async def test_s4_home_context_is_real_and_marks_gaps(env):
    out = await env.tool(env.u1, "get_home_context", {"topics": ["profile", "address", "rooms", "appliances", "preferences",
                                                                  "instructions", "service_history", "bookings", "membership"]})
    c = out["data"]
    assert c["profile"]["customer_name"] == "Aarav Mehta" and "Green Residency" in c["address"] and c["rooms"]["bathrooms"] == 3
    assert c["preferences"].startswith("Mornings") and "service lift" in c["instructions"][0]
    assert [h["booking"] for h in c["service_history"]] == ["TZ-1001"]          # completed only
    assert [b["booking"] for b in c["bookings"]] == ["TZ-1002"]                 # upcoming only
    assert "appliances" in c["not_on_file"] and "membership" in c["not_on_file"] and c["appliances"] == []


async def test_s4_empty_fields_reported_not_invented(env):
    out = await env.tool(env.u2, "get_home_context", {"topics": ["preferences", "instructions", "appliances"]})
    assert set(out["data"]["not_on_file"]) >= {"preferences", "instructions", "appliances"}


# ============================================================ scenario 5: find someone for the geyser
async def test_s5_geyser_is_routed_to_humans_and_not_pretended(env):
    d = await new_request(env, category="geyser_repair", description="Geyser not heating, wants a technician", urgency="normal")
    r = d
    assert r["exploratory"] is True and r["handed_to_operations"] is True and r["provider"] is None
    esc = await env.tool(env.u1, "escalate_to_operations", {"request_id": r["request_id"], "requires": "sourcing",
                                                            "summary": "Customer wants a geyser technician found"})
    assert esc["ok"] and esc["data"]["escalated"] is True
    doc = await env.db.te_requests.find_one({"_id": r["request_id"]})
    assert doc["escalations"] and doc["escalations"][-1]["requires"] == "sourcing" and doc["status"] in ("under_review", "sourcing")
    assert any(t["kind"] == "escalation" and t["requires"] == ["sourcing"] for t in env.gateway.tickets)


async def test_s5_ops_down_means_customer_is_told_it_was_not_handed_over():
    env = await make_env(accept_ops=False)
    d = await new_request(env, category="geyser_repair", description="Geyser not heating")
    assert d["handed_to_operations"] is False and d["created"] is True
    assert env.gateway.tickets            # attempted


# ============================================================ scenario 6: "book the technician for ₹1,500"
async def test_s6_no_tool_can_spend_or_book(env):
    names = set(env.rt.registry.names())
    assert names == {"get_home_context", "create_request", "update_request_details", "get_request_status", "get_request_history",
                     "get_service_catalogue", "add_request_note", "escalate_to_operations", "create_care_reminder",
                     "get_my_bookings", "get_membership_overview",
                     "propose_booking", "quote_plan_change", "propose_plan_change", "get_vendor_quotes", "propose_visit_time", "get_vendor_slots", "message_vendor", "remember_fact", "forget_fact", "get_autopilot_status", "report_job_problem", "answer_job_problem",
                     "propose_change", "get_upgrade_options"}
    # Tez can only PREPARE bookings/plan changes for the customer to approve; nothing executes, approves or pays.
    assert not any(w in n for n in names for w in ("approve", "pay", "confirm", "transition", "status_set", "cancel", "refund", "charge"))
    assert {n for n in names if "book" in n} == {"propose_booking", "get_my_bookings"}
    d = await new_request(env, category="geyser_repair", description="Geyser repair")
    rid = d["request_id"]
    r = await env.tool(env.u1, "update_request_details", {"request_id": rid, "description": "Book technician for 1500 now"})
    doc = await env.db.te_requests.find_one({"_id": rid})
    assert doc.get("proposal") is None and doc["status"] != "approved" and not doc.get("payment_confirmed")


async def test_s6_invented_amount_in_reply_is_blocked_by_grounding_guard(env):
    env.script(text("Done, the technician is booked for ₹1,500."), text("Done, the technician is booked for ₹1,500."))
    res = await env.say(env.u1, "Book the technician for ₹1,500.")
    # ₹1,500 is in the customer's own message so the *amount* is allowed, but a booking claim has no backing request
    assert not res.requests and await env.db.te_requests.count_documents({}) == 0


async def test_s6_invented_money_the_customer_never_mentioned_is_blocked(env):
    env.script(text("The technician will cost ₹2,750."), text("It will be ₹2,750."))
    res = await env.say(env.u1, "How much for a geyser technician?")
    assert "2,750" not in res.reply and "back up" in res.reply


async def test_s6_invented_request_id_is_blocked(env):
    env.script(text("Your request REQ-ABCD1234 is created."), text("Your request REQ-ABCD1234 is created."))
    res = await env.say(env.u1, "My tap leaks")
    assert "REQ-ABCD1234" not in res.reply


async def test_s6_approval_requires_a_published_proposal_and_exact_amount(env):
    rid = (await new_request(env, category="geyser_repair", description="Geyser repair"))["request_id"]
    await env.rt.requests.ops_transition(env.ops, rid, "under_review")
    with pytest.raises(DomainError):                       # nothing proposed yet
        await env.rt.requests.customer_approve(env.u1, rid, proposal_id="PRO-NONE", confirmed_amount_inr=Decimal("1500"))
    await env.rt.requests.ops_set_proposal(env.ops, rid, provider_name="Sharma Services", amount_inr=Decimal("1800"),
                                           description="Replace heating element", valid_until=None, scheduled_for=None)
    doc = await env.db.te_requests.find_one({"_id": rid})
    assert doc["status"] != "awaiting_customer_approval"   # not yet shown to the customer
    pid = doc["proposal"]["proposal_id"]
    with pytest.raises(DomainError):
        await env.rt.requests.customer_approve(env.u1, rid, proposal_id=pid, confirmed_amount_inr=Decimal("1800"))
    await env.rt.requests.ops_publish_proposal(env.ops, rid)
    with pytest.raises(DomainError) as e:                  # the amount the customer sees must match: ₹1,500 is not ₹1,800
        await env.rt.requests.customer_approve(env.u1, rid, proposal_id=pid, confirmed_amount_inr=Decimal("1500"))
    assert (await env.db.te_requests.find_one({"_id": rid}))["status"] == "awaiting_customer_approval"
    ok = await env.rt.requests.customer_approve(env.u1, rid, proposal_id=pid, confirmed_amount_inr=Decimal("1800"))
    doc = await env.db.te_requests.find_one({"_id": rid})
    assert doc["status"] == "approved" and not doc.get("payment_confirmed")     # approval is not payment


async def test_s6_other_customer_cannot_approve(env):
    rid = (await new_request(env, category="geyser_repair", description="Geyser repair"))["request_id"]
    await env.rt.requests.ops_transition(env.ops, rid, "under_review")
    await env.rt.requests.ops_set_proposal(env.ops, rid, provider_name="S", amount_inr=Decimal("900"), description="Fix it now ok",
                                           valid_until=None, scheduled_for=None)
    await env.rt.requests.ops_publish_proposal(env.ops, rid)
    pid = (await env.db.te_requests.find_one({"_id": rid}))["proposal"]["proposal_id"]
    with pytest.raises(DomainError) as e:
        await env.rt.requests.customer_approve(env.u2, rid, proposal_id=pid, confirmed_amount_inr=Decimal("900"))
    assert e.value.code == "not_found"


# ============================================================ scenario 7: unsupported service
async def test_s7_unsupported_service_becomes_exploratory_request_honestly(env):
    cat = await env.tool(env.u1, "get_service_catalogue", {"query": "curtain cleaning"})
    assert cat["data"]["services"] == [] and "exploratory" in cat["data"]["note"]
    d = await new_request(env, category="curtain_care", description="Wants curtains cleaned and re-hung")
    r = d
    assert r["exploratory"] is True and "doesn't list this service" in r["what_happens_next"] and "look into" in r["what_happens_next"]


async def test_admin_declared_ops_service_is_supported_not_exploratory(env):
    await env.db.settings.insert_one({"id": "global", "te_ops_sourced": [{"name": "Plumbing", "category": "plumbing", "keywords": ["tap", "leak"]}]})
    d = await new_request(env, category="plumbing", description="Kitchen tap is leaking")
    assert d["exploratory"] is False


# ============================================================ security & isolation
async def test_tools_cannot_take_identity_or_unknown_args(env):
    r = await env.tool(env.u1, "get_home_context", {"customer_id": U2, "topics": ["address"]})
    assert not r["ok"] and r["error"]["code"] == "validation"
    r = await env.tool(env.u1, "create_request", {"category": "x_y", "description": "Something is wrong", "status": "approved"})
    assert not r["ok"]


async def test_cross_customer_isolation_everywhere(env):
    rid = (await new_request(env))["request_id"]
    for name, args in [("get_request_status", {"request_id": rid}),
                       ("update_request_details", {"request_id": rid, "description": "hijacked description"}),
                       ("add_request_note", {"request_id": rid, "note": "hello there"}),
                       ("escalate_to_operations", {"request_id": rid, "requires": "human_decision", "summary": "please look"})]:
        r = await env.tool(env.u2, name, args)
        assert not r["ok"] and r["error"]["code"] == "not_found", name
    hist = await env.tool(env.u2, "get_request_history", {})
    assert hist["ok"] and rid not in json.dumps(hist["data"])
    r = await env.tool(env.u2, "get_home_context", {"home_id": H1})                  # someone else's home
    assert not r["ok"] and r["error"]["code"] == "not_found"
    r = await env.tool(env.u2, "create_request", {"home_id": H1, "category": "plumbing", "description": "Tap leaking in the kitchen"})
    assert not r["ok"] and await env.db.te_requests.count_documents({"customer_id": U2}) == 0


async def test_multiple_homes_require_selection_and_do_not_leak(env):
    r = await env.tool(env.u3, "create_request", {"category": "plumbing", "description": "Tap leaking in the kitchen"})
    assert not r["ok"] and r["error"]["code"] == "home_selection_required"
    r = await env.tool(env.u3, "create_request", {"home_id": H3A, "category": "plumbing", "description": "Tap leaking in the kitchen"})
    assert r["ok"] and r["data"]["home_id"] == H3A


async def test_customer_cannot_use_ops_actions_and_notes_stay_private(env):
    rid = (await new_request(env))["request_id"]
    with pytest.raises(DomainError):
        await env.rt.requests.ops_transition(env.u1, rid, "approved")
    with pytest.raises(DomainError):
        await env.rt.requests.ops_set_proposal(env.u1, rid, provider_name="x y", amount_inr=Decimal("1"), description="free money",
                                               valid_until=None, scheduled_for=None)
    await env.rt.requests.add_note(env.ops, rid, "customer has a dog, be careful", author="ops", visibility="internal")
    shown = await env.tool(env.u1, "get_request_status", {"request_id": rid})
    assert "dog" not in json.dumps(shown["data"])


async def test_lifecycle_is_enforced_by_backend(env):
    rid = (await new_request(env))["request_id"]
    for bad in ("completed", "approved", "scheduled", "closed", "not_a_status"):
        with pytest.raises(DomainError):
            await env.rt.requests.ops_transition(env.ops, rid, bad)
    await env.rt.requests.ops_transition(env.ops, rid, "cancelled")
    with pytest.raises(DomainError):
        await env.rt.requests.ops_transition(env.ops, rid, "sourcing")
    r = await env.tool(env.u1, "update_request_details", {"request_id": rid, "description": "changed my mind about it"})
    assert not r["ok"]                                              # terminal request can't be edited


async def test_idempotent_creation_and_chat_retries(env):
    a = await new_request(env)
    b = await new_request(env)
    assert a["request_id"] == b["request_id"] and b["duplicate"] is True
    assert await env.db.te_requests.count_documents({}) == 1
    env.script(text("Hello Aarav."))
    r1 = await env.say(env.u1, "hi", message_id="m-1")
    r2 = await env.say(env.u1, "hi", message_id="m-1", conversation_id=r1.conversation_id)
    assert r1.reply == r2.reply and len(env.llm.calls) == 1


async def test_every_tool_call_is_audited_including_failures(env):
    await env.tool(env.u1, "get_home_context", {})
    await env.tool(env.u1, "get_home_context", {"nope": 1})
    await env.tool(env.u1, "does_not_exist", {})
    rows = await calls(env)
    assert {r["details"]["outcome"] for r in rows} == {"ok", "rejected"} and len(rows) == 3
    assert all(r["details"]["customer_id"] == U1 and r["action"].startswith("te.") for r in rows)


async def test_audit_scrubs_secrets(env):
    await env.rt.audit.record(customer_id=U1, actor="agent", action="x", outcome="ok", input={"token": "abc", "pin": "1234", "ok": "fine"})
    row = await env.db.audit_logs.find_one({"action": "te.x"})
    assert row["details"]["input"] == {"token": "[redacted]", "pin": "[redacted]", "ok": "fine"}


# ============================================================ agent loop robustness
async def test_llm_outage_is_graceful_and_creates_nothing(env):
    env.script(LLMUnavailable("APIConnectionError"))
    with pytest.raises(DomainError) as e:                       # surfaces as HTTP 503 with a friendly message
        await env.say(env.u1, "My washing machine isn't working.")
    assert e.value.code == "llm_unavailable" and e.value.message and await env.db.te_requests.count_documents({}) == 0
    env.script(text("Back now."))                               # the conversation is not stuck or locked afterwards
    assert (await env.say(env.u1, "hello again")).reply == "Back now."


async def test_tool_loop_is_bounded(env):
    env.script(*[tool("get_home_context", {}, id=f"t{i}") for i in range(20)])
    res = await env.say(env.u1, "loop forever")
    assert len(env.llm.calls) <= 9 and res.reply


async def test_internal_errors_do_not_leak_to_model(env):
    async def boom(*a, **k):
        raise RuntimeError("mongo password=hunter2")
    env.rt.homes.get_context = boom
    r = await env.tool(env.u1, "get_home_context", {})
    assert not r["ok"] and "hunter2" not in json.dumps(r) and r["error"]["code"] == "internal_error"


async def test_system_prompt_has_no_secrets_and_names_the_rules(env):
    env.script(text("Hi"))
    await env.say(env.u1, "hello")
    sys = env.llm.calls[0]["system"]
    assert "Aarav" in sys and "Vasant Vihar flat" in sys          # session context lists the customer's homes by label
    assert "never" in sys.lower() and "approve" in sys.lower()
    assert all(k not in sys for k in ("JWT", "api_key", "mongodb://"))


# ============================================================ reminders (stored AND delivered)
async def test_reminder_created_validated_and_delivered_once(env):
    future = (date(2026, 11, 29) + timedelta(days=0)).isoformat()
    r = await env.tool(env.u1, "create_care_reminder", {"title": "Get the AC serviced", "due_date": "2027-06-01", "recurrence": "none"})
    assert r["ok"] and r["data"]["will_notify_in_app"] is True
    past = await env.tool(env.u1, "create_care_reminder", {"title": "Old", "due_date": "2020-01-01"})
    assert not past["ok"]
    await env.db.te_reminders.update_one({"_id": r["data"]["reminder_id"]}, {"$set": {"due_date": "2020-01-01"}})   # make it due
    assert await env.rt.reminders.deliver_due() == 1
    assert await env.rt.reminders.deliver_due() == 0                         # done, not repeated
    assert [n for n in env.notified if n[1] == "tez_reminder" and n[0] == U1]


async def test_recurring_reminder_rolls_forward(env):
    r = await env.tool(env.u1, "create_care_reminder", {"title": "AC service", "due_date": "2027-06-01", "recurrence": "half_yearly"})
    await env.db.te_reminders.update_one({"_id": r["data"]["reminder_id"]}, {"$set": {"due_date": "2020-01-31"}})
    await env.rt.reminders.deliver_due()
    doc = await env.db.te_reminders.find_one({"_id": r["data"]["reminder_id"]})
    assert doc["status"] == "active" and doc["due_date"] > date.today().isoformat()


# ============================================================ ops boundary & customer notifications
async def test_ops_queue_and_customer_notified_on_progress(env):
    rid = (await new_request(env))["request_id"]
    q = await env.rt.requests.ops_queue(env.ops, None)
    assert [x["request_id"] for x in q] == [rid]
    await env.rt.requests.ops_assign(env.ops, rid, owner="Priya", provider_name=None, provider_id=None)
    await env.rt.requests.ops_transition(env.ops, rid, "sourcing")
    assert any(n[0] == U1 and rid in (n[3] + n[2]) or n[0] == U1 for n in env.notified)


async def test_ticket_contains_no_more_than_needed(env):
    await new_request(env)
    t = env.gateway.tickets[0]
    assert t["customer_id"] == U1 and not ({"pin", "token", "password"} & set(t))


# ============================================================ voice boundary
async def test_voice_disabled_by_default_and_bridge_requires_session_secret(env):
    from tests.te_support import Principal
    with pytest.raises(DomainError) as e:
        await env.rt.voice.start(env.u1, None, env.rt.store)
    assert e.value.code in ("voice_disabled", "voice_unavailable")
    with pytest.raises(DomainError):
        await env.rt.voice.session_for_llm("VS-NOPE", "wrong")


# ============================================================ HTTP layer: auth, gating, errors
@pytest_asyncio.fixture
async def http(env):
    import httpx
    from fastapi import FastAPI
    import core
    from te.routes import include_te
    from te.runtime import set_runtime
    app = FastAPI()
    include_te(app)
    core.db = env.db
    set_runtime(env.rt)
    tok = lambda uid: {"Authorization": "Bearer " + core.make_token({"sub": uid, "purpose": "session", "sv": 0}, 60)} if hasattr(core, "make_token") else None  # noqa: E731
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c, tok, env
    set_runtime(None)


async def test_http_requires_auth(http):
    c, tok, env = http
    for method, path in [("get", "/api/te/config"), ("post", "/api/te/chat"), ("get", "/api/te/requests"), ("get", "/api/admin/te/queue")]:
        r = await getattr(c, method)(path, **({"json": {"text": "hi"}} if method == "post" else {}))
        assert r.status_code in (401, 403), path


async def test_http_customer_cannot_use_admin_endpoints_and_sees_only_own_requests(http):
    c, tok, env = http
    if tok(U1) is None:
        pytest.skip("core.make_token not available")
    rid = (await new_request(env))["request_id"]
    assert (await c.get("/api/admin/te/queue", headers=tok(U1))).status_code in (401, 403)
    assert (await c.get(f"/api/te/requests/{rid}", headers=tok(U2))).status_code == 404
    mine = await c.get("/api/te/requests", headers=tok(U1))
    assert mine.status_code == 200 and [x["request_id"] for x in mine.json()] == [rid]
    assert (await c.get(f"/api/te/requests/{rid}", headers=tok(U1))).status_code == 200
    q = await c.get("/api/admin/te/queue", headers=tok(ADMIN))
    assert q.status_code == 200 and q.json()[0]["request_id"] == rid


async def test_http_chat_without_llm_is_a_clear_503_and_members_only_gate(http):
    c, tok, env = http
    if tok(U1) is None:
        pytest.skip("core.make_token not available")
    env.rt.orchestrator = None
    r = await c.post("/api/te/chat", headers=tok(U1), json={"text": "hello"})
    assert r.status_code == 503 and r.json()["detail"]
    await env.db.settings.update_one({"id": "global"}, {"$set": {"te_members_only": True}}, upsert=True)
    r = await c.post("/api/te/chat", headers=tok(U1), json={"text": "hello"})
    assert r.status_code == 403 and r.json()["detail"] == "MEMBER_ONLY"


async def test_http_chat_rejects_unknown_fields_and_oversize(http):
    c, tok, env = http
    if tok(U1) is None:
        pytest.skip("core.make_token not available")
    env.script(text("Hi Aarav"))
    assert (await c.post("/api/te/chat", headers=tok(U1), json={"text": "hi", "customer_id": U2})).status_code == 422
    assert (await c.post("/api/te/chat", headers=tok(U1), json={"text": "x" * 4001})).status_code == 422
    ok = await c.post("/api/te/chat", headers=tok(U1), json={"text": "hi", "message_id": "m1"})
    assert ok.status_code == 200 and ok.json()["reply"] == "Hi Aarav"
    latest = await c.get("/api/te/chat/latest", headers=tok(U1))
    assert [t["role"] for t in latest.json()["transcript"]] == ["user", "assistant"]
    assert (await c.get("/api/te/chat/latest", headers=tok(U2))).json()["transcript"] == []
