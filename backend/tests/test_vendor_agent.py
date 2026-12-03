"""Shadow-mode vendor agent: drafts, approval, staleness, and the guarantees around money and duplicates."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import asyncio

import pytest
import pytest_asyncio
from fastapi import HTTPException

import vendor_agent as VA
import vendor_ops as VO
import vendors as VD
from tests.test_vendors import ADMIN, book, db, make_vendor, quoted  # noqa: F401

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def env(db):  # noqa: F811
    VA.db = VO.db = db
    VO.refund_fn = None
    await db.settings.update_one({"id": "global"}, {"$set": {"vendor_agent_auto": []}}, upsert=True)   # shadow tests: nothing runs unless a test opts in
    return db


async def drafts(db, status="pending"):
    return await db.agent_drafts.find({"status": status}, {"_id": 0}).to_list(50)


async def test_rfq_goes_to_best_verified_matches_only_and_is_written_once(env):
    db = env
    good = [await make_vendor(db, mobile=f"98111111{i}0", name=f"Good {i}") for i in range(4)]
    await make_vendor(db, mobile="9822222220", name="Unverified", verified=False, checks={})
    other = await make_vendor(db, mobile="9833333330", name="Other trade")
    await db.users.update_one({"id": other["id"]}, {"$set": {"partner.categories": ["plumbing"]}})
    far = await make_vendor(db, mobile="9844444440", name="Far away", service_areas=["Mumbai"])
    assert (await VA.scan())["created"] == 1
    d = (await drafts(db))[0]
    assert d["skill"] == "request_quotes" and d["action"]["type"] == "send_rfq"
    ids = set(d["action"]["vendor_ids"])
    assert len(ids) == 3 and ids <= {g["id"] for g in good}
    assert other["id"] not in ids and far["id"] not in ids
    assert (await VA.scan()) == {"created": 0, "stale": 0, "auto": 0}                      # same facts, no second draft
    assert await db.vendor_leads.count_documents({}) == 0                         # shadow: nothing sent yet


async def test_approve_sends_quotes_and_writes_the_trail(env):
    db = env
    await make_vendor(db, name="Cool Air")
    await VA.scan()
    d = (await drafts(db))[0]
    out = await VA.decide(d["id"], ADMIN, True)
    assert out["status"] == "executed" and await db.vendor_leads.count_documents({"request_id": "TZR1"}) == 1
    ev = await db.case_events.find_one({"kind": "rfq_sent"})
    assert ev["actor"] == "agent"
    with pytest.raises(HTTPException) as e:                                          # double click / second admin
        await VA.decide(d["id"], ADMIN, True)
    assert e.value.status_code == 409 and await db.vendor_leads.count_documents({}) == 1


async def test_concurrent_approvals_run_once(env):
    db = env
    await make_vendor(db, name="Cool Air")
    await VA.scan()
    d = (await drafts(db))[0]
    res = await asyncio.gather(VA.decide(d["id"], ADMIN, True), VA.decide(d["id"], ADMIN, True), return_exceptions=True)
    assert sum(1 for r in res if isinstance(r, dict)) == 1
    assert await db.vendor_leads.count_documents({}) == 1


async def test_draft_goes_stale_when_a_person_acts_first(env):
    db = env
    v = await make_vendor(db, name="Cool Air")
    await VA.scan()
    d = (await drafts(db))[0]
    await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"]]), ADMIN)         # admin did it by hand meanwhile
    with pytest.raises(HTTPException) as e:
        await VA.decide(d["id"], ADMIN, True)
    assert e.value.status_code == 409
    assert (await db.agent_drafts.find_one({"id": d["id"]}))["status"] == "stale"
    assert await db.vendor_leads.count_documents({}) == 1                            # no duplicate lead


async def test_scan_retires_drafts_whose_facts_changed(env):
    db = env
    v = await make_vendor(db, name="Cool Air")
    await VA.scan()
    await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"]]), ADMIN)
    out = await VA.scan()
    assert out["stale"] == 1 and not await drafts(db)


async def test_no_vendor_available_escalates_instead_of_guessing(env):
    db = env
    await VA.scan()
    d = (await drafts(db))[0]
    assert d["action"]["type"] == "escalate"
    await VA.decide(d["id"], ADMIN, True)
    assert await db.notifications.count_documents({"user_id": "adm"}) >= 1


async def test_reject_and_off_switch(env):
    db = env
    await make_vendor(db, name="Cool Air")
    await VA.scan()
    d = (await drafts(db))[0]
    await VA.decide(d["id"], ADMIN, False, reason="I'll call them")
    assert (await db.agent_drafts.find_one({"id": d["id"]}))["status"] == "rejected"
    assert await db.vendor_leads.count_documents({}) == 0
    await VA.scan()
    assert await db.agent_drafts.count_documents({}) == 1                            # a rejected draft isn't re-proposed
    await db.agent_drafts.delete_many({})
    await VA.set_mode(VA.ModeIn(mode="off"), ADMIN)
    assert (await VA.scan())["created"] == 0


async def test_recommendation_draft_uses_the_fixed_score_and_updates_with_new_quotes(env):
    db = env
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    b, lb = await quoted(db, "9822222222", "Chill Fix", 2600)
    await db.vendor_leads.delete_many({"request_id": "TZR1", "status": "open"})
    await VA.scan()
    rec = next(d for d in await drafts(db) if d["skill"] == "recommend")
    expected, _ = VD._recommend([await VD._card(await db.vendor_leads.find_one({"id": i})) for i in (la, lb)])
    assert rec["action"]["lead_id"] == expected
    assert "Cool Air" in rec["customer_message"] and "Nothing is charged" in rec["customer_message"]
    await VA.decide(rec["id"], ADMIN, True, message="Two quotes are in. Cool Air looks best. Nothing is charged until you pay.")
    n = await db.notifications.find_one({"user_id": "cust", "title": "Your quotes are ready"})
    assert n and "Two quotes are in" in n["body"]
    c, lc = await quoted(db, "9833333333", "Third Co", 2200)                         # a new quote changes the facts
    await VA.scan()
    again = [d for d in await drafts(db) if d["skill"] == "recommend"]
    assert len(again) == 1 and again[0]["key"] != rec["key"]


async def test_single_quote_waits_for_the_others_then_is_shared_without_a_recommendation(env):
    db = env
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    other = await make_vendor(db, mobile="9822222222", name="Chill Fix")
    await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[other["id"]]), ADMIN)     # still waiting on this one
    await VA.scan()
    assert not [d for d in await drafts(db) if d["skill"] == "recommend"]
    await db.vendor_leads.update_one({"id": la}, {"$set": {"quote.at": "2020-01-01T00:00:00Z"}})
    await VA.scan()
    rec = [d for d in await drafts(db) if d["skill"] == "recommend"]
    assert len(rec) == 1 and "Cool Air" in rec[0]["customer_message"] and "suggestion" not in rec[0]["customer_message"]


async def test_silent_vendor_triggers_a_draft_to_invite_others(env):
    db = env
    a = await make_vendor(db, name="Silent Co")
    await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[a["id"]]), ADMIN)
    b = await make_vendor(db, mobile="9822222222", name="Backup Co")
    await VA.scan()
    assert not await drafts(db)                                                       # not silent yet
    await db.vendor_leads.update_one({"request_id": "TZR1"}, {"$set": {"alerts.rfq_escalate": "x"}})
    await VA.scan()
    d = (await drafts(db))[0]
    assert d["action"]["vendor_ids"] == [b["id"]]


async def test_no_show_draft_never_moves_money_and_reopens_quotes(env):
    db = env
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    b, lb = await quoted(db, "9822222222", "Chill Fix", 2600)
    await book(db, la)
    await VA.scan()
    assert not [d for d in await drafts(db) if d["skill"] == "no_show"]               # not flagged, no draft
    await db.vendor_leads.update_one({"id": la}, {"$set": {"alerts.no_show_flag": "x"}})
    await VA.scan()
    d = next(d for d in await drafts(db) if d["skill"] == "no_show")
    await VA.decide(d["id"], ADMIN, True)
    lead = await db.vendor_leads.find_one({"id": la})
    assert lead["status"] == "no_show" and lead["refund"]["status"] == "pending"      # pending, an admin still approves it
    assert (await db.vendor_leads.find_one({"id": lb}))["status"] == "quoted"          # the other quote is back on offer
    assert not await db.refunds.find_one({}) if "refunds" in await db.list_collection_names() else True


async def test_no_show_draft_is_not_proposed_once_work_has_started(env):
    db = env
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    await book(db, la)
    await db.vendor_leads.update_one({"id": la}, {"$set": {"alerts.no_show_flag": "x", "started_at": "2026-12-02T10:00:00Z"}})
    await VA.scan()
    assert not [d for d in await drafts(db) if d["skill"] == "no_show"]


async def test_a_failing_action_is_recorded_and_changes_nothing(env, monkeypatch):
    db = env
    await make_vendor(db, name="Cool Air")
    await VA.scan()
    d = (await drafts(db))[0]

    async def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(VD, "create_leads", boom)
    with pytest.raises(HTTPException) as e:
        await VA.decide(d["id"], ADMIN, True)
    assert e.value.status_code == 500
    row = await db.agent_drafts.find_one({"id": d["id"]})
    assert row["status"] == "failed" and await db.vendor_leads.count_documents({}) == 0


async def test_only_allowlisted_actions_exist():
    assert VA.ACTIONS == {"send_rfq", "recommend", "escalate", "schedule_help", "no_show", "assign_partner"}
    assert not any(w in a for a in VA.ACTIONS for w in ("refund", "pay", "award", "price", "charge"))


# ------------------------------------------------------------------ autonomy
async def test_nothing_runs_on_its_own_by_default(env):
    db = env
    await make_vendor(db, name="Cool Air")
    out = await VA.scan()
    assert out["auto"] == 0 and await db.vendor_leads.count_documents({}) == 0


async def test_auto_quote_requests_run_once_and_are_labelled(env):
    db = env
    await make_vendor(db, name="Cool Air")
    await VA.set_autonomy(VA.AutonomyIn(actions=["send_rfq"]), ADMIN)
    assert (await VA.scan())["auto"] == 1
    assert await db.vendor_leads.count_documents({"request_id": "TZR1"}) == 1
    row = await db.agent_drafts.find_one({})
    assert row["status"] == "executed" and row["decided_by"] == VA.AUTO_WHO
    assert (await VA.scan())["auto"] == 0 and await db.vendor_leads.count_documents({}) == 1
    assert (await db.case_events.find_one({"kind": "rfq_sent"}))["actor"] == "agent"


async def test_no_show_can_never_be_automatic(env):
    db = env
    with pytest.raises(HTTPException) as e:
        await VA.set_autonomy(VA.AutonomyIn(actions=["no_show"]), ADMIN)
    assert e.value.status_code == 400
    await db.settings.update_one({"id": "global"}, {"$set": {"vendor_agent_auto": ["no_show", "send_rfq"]}}, upsert=True)   # even if forced into the database
    assert await VA.autonomy() == ["send_rfq"]
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    await book(db, la)
    await db.vendor_leads.update_one({"id": la}, {"$set": {"alerts.no_show_flag": "x"}})
    await VA.scan()
    assert (await db.vendor_leads.find_one({"id": la}))["status"] == "won"
    assert [d for d in await drafts(db) if d["skill"] == "no_show"]


async def test_off_switch_stops_automatic_actions(env):
    db = env
    await make_vendor(db, name="Cool Air")
    await VA.set_autonomy(VA.AutonomyIn(actions=["send_rfq"]), ADMIN)
    await VA.set_mode(VA.ModeIn(mode="off"), ADMIN)
    await VA.scan()
    assert await db.vendor_leads.count_documents({}) == 0


async def test_hourly_ceiling_limits_automatic_actions(env, monkeypatch):
    db = env
    monkeypatch.setattr(VA, "AUTO_PER_HOUR", 2)
    await VA.set_autonomy(VA.AutonomyIn(actions=["escalate"]), ADMIN)
    for i in range(4):
        await db.te_requests.insert_one({"_id": f"R{i}", "customer_id": "cust", "home_id": "h1", "category": "pest_control", "description": "x", "status": "sourcing", "approval": None})
    await db.te_requests.update_one({"_id": "TZR1"}, {"$set": {"status": "closed"}})
    assert (await VA.scan())["auto"] == 2
    assert len(await drafts(db)) == 2                                                  # the rest wait for a person


async def test_failed_automatic_action_is_not_retried_and_tells_the_team(env, monkeypatch):
    db = env
    await make_vendor(db, name="Cool Air")
    await VA.set_autonomy(VA.AutonomyIn(actions=["send_rfq"]), ADMIN)

    async def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(VD, "create_leads", boom)
    await VA.scan()
    await VA.scan()
    assert (await db.agent_drafts.find_one({}))["status"] == "failed" and await db.agent_drafts.count_documents({}) == 1
    assert await db.notifications.count_documents({"user_id": "adm", "title": "Tez couldn't complete an action"}) == 1


async def test_automatic_recommendation_is_sent_once(env):
    db = env
    await quoted(db, "9811111111", "Cool Air", 2000)
    await quoted(db, "9822222222", "Chill Fix", 2600)
    await db.vendor_leads.delete_many({"request_id": "TZR1", "status": "open"})
    await VA.set_autonomy(VA.AutonomyIn(actions=["recommend"]), ADMIN)
    await VA.scan()
    await VA.scan()
    assert await db.notifications.count_documents({"user_id": "cust", "title": "Your quotes are ready"}) == 1
