"""Home Management Engine tests: in-memory Mongo, real FastAPI routes, real membership activation. No network."""
from __future__ import annotations

import os
from datetime import date, timedelta

for k, v in {"MONGO_URL": "mongodb://localhost:27017", "DB_NAME": "home_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from mongomock_motor import AsyncMongoMockClient

import core as C
from home_engine import logic as L
from home_engine import service as S
from home_engine.routes import include_home

U1, U2, ADMIN, PRO, PRO2 = "u-1", "u-2", "u-admin", "u-pro", "u-pro2"
H1, H2 = "h-1", "h-2"
SVC_BATH, SVC_KITCHEN = "svc-bath", "svc-kitchen"


def tok(uid):
    return {"Authorization": "Bearer " + C.make_token({"sub": uid, "purpose": "session", "sv": 0}, 60)}


def plan_doc(tier, **extra):
    return {"id": f"plan-{tier}", "name": tier.title(), "price": 999, "gst_rate": 18, "duration_days": 30, "visits_per_cycle": 0,
            "included_service_ids": [], "home": {"tier": tier, "setup_method": "assisted" if tier == "gold" else "self",
                                                 "inspection": {"included": tier == "gold"}}, "active": True, **extra}


def intent(tier, household_id=None, address=None, renewal=False, membership_id=None, with_visits=False):
    ents = [{"service_id": SVC_BATH, "name": "Bathroom Care", "unit_label": "bathroom", "units_per_visit": 1, "visits_per_month": 2.0,
             "visits_total": 2}] if with_visits else []
    q = {"plan_id": f"plan-{tier}", "name": tier.title(), "custom": False, "period_price": 999, "gst_rate": 18, "period_days": 30,
         "entitlements": ents, "complimentary": [], "products": [], "terms": "", "commitment_months": 1, "billing": "monthly", "config": None}
    return {"plan_id": q["plan_id"], "household_id": household_id, "renewal": renewal, "membership_id": membership_id, "quote": q, "address": address}


@pytest_asyncio.fixture
async def env(monkeypatch):
    import membership_engine as ME
    db = AsyncMongoMockClient()["home_test"]
    C.db = db
    ME.db = db
    ts = C.now_iso()
    for uid, role in ((U1, "customer"), (U2, "customer"), (ADMIN, "admin"), (PRO, "partner"), (PRO2, "partner")):
        await db.users.insert_one({"id": uid, "name": uid, "mobile": "+91" + uid[-3:] * 3, "role": role, "status": "active", "session_version": 0, "created_at": ts})
    for hid, uid in ((H1, U1), (H2, U2)):
        await db.households.insert_one({"id": hid, "user_id": uid, "name": "Home", "flat": "4B", "society": "Green", "address": "", "locality": "Vasant Vihar",
                                        "city": "Gurugram", "pincode": "122001", "access_instructions": "", "bathrooms": 2, "preferences": "", "created_at": ts})
    await db.services.insert_many([
        {"id": SVC_BATH, "name": "Bathroom Care", "category": "Bathroom", "price": 338, "gst_rate": 18, "duration_mins": 60, "active": True},
        {"id": SVC_KITCHEN, "name": "Kitchen Care", "category": "Kitchen", "price": 0, "active": False, "coming_soon": True}])
    await db.plans.insert_many([plan_doc("premium"), plan_doc("gold")])

    async def fake_availability(service, days=None, member=False):
        return env.free

    monkeypatch.setattr(C, "availability", fake_availability)
    import push

    async def no_push(*a, **k):
        return None
    monkeypatch.setattr(push, "send_push", no_push)
    app = FastAPI()
    include_home(app)
    env = type("Env", (), {})()
    env.db, env.free = db, []
    env.c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    env.ME = ME
    yield env
    await env.c.aclose()


async def activate(env, user_id, tier, household_id=None, **kw):
    q = intent(tier, household_id, **kw)
    return await env.ME.activate_membership(user_id, q, f"ord-{user_id}-{tier}-{C.uid()}", "app")


async def gold_ready_to_inspect(env, uid=U1, hid=H1):
    m = await activate(env, uid, "gold", hid)
    return m


def tomorrow(n=1):
    return (C.today_ist() + timedelta(days=n)).isoformat()


async def full_checklist(env, hid, iid, who):
    st = (await env.c.get(f"/api/home/overview?household_id={hid}", headers=tok(U1))).json()
    for b in st["bathrooms"]:
        r = await env.c.put(f"/api/home/{hid}/bathrooms/{b['id']}", headers=tok(who), json={"bathroom_type": "attached", "condition": "fair"})
        assert r.status_code == 200, r.text
    kid = (await env.c.post(f"/api/home/{hid}/rooms", headers=tok(who), json={"type": "kitchen", "name": "Kitchen"})).json()["id"]
    kit = (await env.db.home_kitchens.find_one({"room_id": kid}))["id"]
    assert (await env.c.put(f"/api/home/{hid}/kitchens/{kit}", headers=tok(who), json={"kitchen_type": "modular", "condition": "good"})).status_code == 200
    r = await env.c.put(f"/api/home/pro/inspections/{iid}/checklist", headers=tok(who), json={
        "sections": {"bathrooms": {"done": True}, "kitchen": {"done": True}, "maintenance": {"done": True}},
        "maintenance": {"plumbing": "none", "electrical": "minor", "leakage": "none", "dampness": "none"},
        "recommendations": [{"title": "Fix bathroom exhaust fan", "detail": "Noisy, weak suction"}]})
    assert r.status_code == 200, r.text


# ============================================================ pure rules
def test_score_weights_and_parts():
    parts = {"basic": 1, "layout": 1, "bathrooms": 1, "kitchen": 0, "assets": 0.5, "preferences": 0}
    assert L.completion_score(parts, L.DEFAULTS["weights"]) == 20 + 20 + 20 + 0 + 10 + 0
    assert L.completion_score({k: 0 for k in L.DEFAULTS["weights"]}, L.DEFAULTS["weights"]) == 0


def test_next_service_uses_interval_and_falls_back_to_installation():
    assert L.next_service_on("2026-01-01", None, 180) == "2026-06-30"
    assert L.next_service_on(None, "2026-01-01", 90) == "2026-04-01"
    assert L.next_service_on(None, None, 90) is None and L.next_service_on("2026-01-01", None, None) is None
    d = date(2026, 12, 1)
    assert L.maintenance_state("2026-11-30", d, 14) == "overdue" and L.maintenance_state("2026-12-10", d, 14) == "soon"
    assert L.maintenance_state("2027-03-01", d, 14) == "ok" and L.maintenance_state(None, d, 14) == "unknown"


def test_lifecycle_separates_membership_from_readiness():
    p = {k: 1 for k in L.DEFAULTS["weights"]}
    assert L.lifecycle("active", "premium", None, True, p, True) == "operational"
    assert L.lifecycle("active", "gold", None, False, p, True) == "inspection_pending"
    assert L.lifecycle("active", "gold", {"status": "scheduled"}, False, p, True) == "inspection_scheduled"
    assert L.lifecycle("active", "premium", None, False, p, False) == "onboarding_pending"
    assert L.lifecycle("active", "premium", None, False, p, True) == "home_profile_pending"
    assert L.lifecycle("cancelled", "gold", None, True, p, True) == "cancelled" and L.lifecycle("paused", "gold", None, True, p, True) == "suspended"


def test_proposed_date_respects_weekdays_and_availability():
    mon = date(2026, 12, 7)
    free = {"2026-12-08", "2026-12-12"}
    assert L.proposed_visit_date({"weekdays": [5]}, mon, free) == "2026-12-12"      # Saturday only
    assert L.proposed_visit_date({"weekdays": [6]}, mon, free) is None               # nothing free on Sundays -> a human must schedule


# ============================================================ activation + household mapping
@pytest.mark.asyncio
async def test_gold_activation_links_existing_household_and_grants_one_inspection(env):
    m = await activate(env, U1, "gold")                                   # no household in intent: reuse U1's existing one
    assert m["household_id"] == H1 and m["home_linked"]
    assert await env.db.households.count_documents({"user_id": U1}) == 1  # no duplicate household
    assert await env.db.home_profiles.count_documents({"household_id": H1}) == 1
    assert await env.db.home_bathrooms.count_documents({"household_id": H1}) == 2   # household.bathrooms=2 -> two bathroom entities
    assert await S.entitlement(H1) == {"granted": 1, "consumed": 0, "available": 1}


@pytest.mark.asyncio
async def test_renewal_and_repurchase_never_grant_a_second_inspection(env):
    m = await activate(env, U1, "gold")
    again = await env.ME.activate_membership(U1, intent("gold", renewal=True, membership_id=m["id"]), "ord-renew", "app")
    assert again["id"] == m["id"]
    await env.db.memberships.update_one({"id": m["id"]}, {"$set": {"status": "expired"}})
    await activate(env, U1, "gold")                                       # a brand-new membership instance for the same household
    assert (await S.entitlement(H1))["granted"] == 1
    assert await env.db.memberships.count_documents({"user_id": U1}) == 2   # history preserved, not overwritten


@pytest.mark.asyncio
async def test_premium_gets_no_inspection_entitlement(env):
    await activate(env, U1, "premium")
    assert (await S.entitlement(H1))["granted"] == 0
    st = (await env.c.get("/api/home/overview", headers=tok(U1))).json()
    assert st["tier"] == "premium"
    r = await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": tomorrow(), "slot": "10:00"})
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_new_customer_without_household_gets_exactly_one(env):
    await env.db.users.insert_one({"id": "u-new", "name": "New", "mobile": "+919000000000", "role": "customer", "status": "active", "session_version": 0})
    addr = {"flat": "9A", "society": "Palm", "locality": "Sector 50", "city": "Gurugram", "pincode": "122018", "bathrooms": 3}
    for _ in range(2):
        await activate(env, "u-new", "premium", address=addr)
    hs = await env.db.households.find({"user_id": "u-new"}).to_list(10)
    assert len(hs) == 1 and hs[0]["flat"] == "9A" and await env.db.home_bathrooms.count_documents({"household_id": hs[0]["id"]}) == 3


@pytest.mark.asyncio
async def test_activation_survives_home_engine_failure(env, monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("down")
    import home_engine
    monkeypatch.setattr("home_engine.on_membership_activated", boom)
    m = await activate(env, U1, "gold")
    assert m["status"] == "active"                                         # payment-verified membership is never undone


@pytest.mark.asyncio
async def test_draft_plans_have_no_price_and_are_unpublished(env):
    await env.db.plans.delete_many({})
    await S.ensure_home_plan_drafts()
    await S.ensure_home_plan_drafts()                                      # idempotent
    plans = await env.db.plans.find({}).to_list(10)
    assert {p["home"]["tier"] for p in plans} == {"premium", "gold"} and len(plans) == 2
    assert all(p["price"] == 0 and p["active"] is False for p in plans)


# ============================================================ access control
@pytest.mark.asyncio
async def test_other_customers_cannot_see_or_change_a_household(env):
    await activate(env, U1, "premium")
    assert (await env.c.get(f"/api/home/overview?household_id={H1}", headers=tok(U2))).status_code == 404
    assert (await env.c.post(f"/api/home/{H1}/rooms", headers=tok(U2), json={"type": "bedroom"})).status_code == 404
    assert (await env.c.post(f"/api/home/{H1}/assets", headers=tok(U2), json={"category": "other"})).status_code == 404
    assert (await env.c.get("/api/admin/home/households", headers=tok(U1))).status_code == 403
    assert (await env.c.get(f"/api/home/overview?household_id={H1}")).status_code in (401, 403)
    assert (await env.c.get(f"/api/home/overview?household_id={H1}", headers=tok(ADMIN))).status_code == 200


@pytest.mark.asyncio
async def test_unassigned_partner_cannot_touch_a_home(env):
    await activate(env, U1, "gold")
    assert (await env.c.post(f"/api/home/{H1}/rooms", headers=tok(PRO), json={"type": "bedroom"})).status_code == 404
    assert (await env.c.get("/api/home/pro/inspections", headers=tok(U1))).status_code == 403


# ============================================================ rooms, bathrooms, assets
@pytest.mark.asyncio
async def test_layout_rooms_overlap_bounds_and_cascade(env):
    await activate(env, U1, "premium")
    ok = await env.c.post(f"/api/home/{H1}/rooms", headers=tok(U1), json={"type": "bedroom", "name": "Master", "pos": {"x": 0, "y": 0, "w": 3, "h": 3}})
    assert ok.status_code == 200
    assert (await env.c.post(f"/api/home/{H1}/rooms", headers=tok(U1), json={"type": "study", "pos": {"x": 2, "y": 2, "w": 2, "h": 2}})).status_code == 409
    assert (await env.c.post(f"/api/home/{H1}/rooms", headers=tok(U1), json={"type": "study", "pos": {"x": 11, "y": 0, "w": 3, "h": 1}})).status_code == 400
    assert (await env.c.post(f"/api/home/{H1}/rooms", headers=tok(U1), json={"type": "garage"})).status_code == 400
    assert (await env.c.post(f"/api/home/{H1}/rooms", headers=tok(U1), json={"type": "study", "pos": {"x": 3, "y": 0, "w": 2, "h": 2}, "floor": 1})).status_code == 200  # another floor is free
    b = await env.c.post(f"/api/home/{H1}/rooms", headers=tok(U1), json={"type": "bathroom", "name": "Powder room"})
    assert await env.db.home_bathrooms.count_documents({"room_id": b.json()["id"]}) == 1
    await env.c.delete(f"/api/home/{H1}/rooms/{b.json()['id']}", headers=tok(U1))
    assert await env.db.home_bathrooms.count_documents({"room_id": b.json()["id"]}) == 0


@pytest.mark.asyncio
async def test_completion_score_follows_the_profile_and_is_not_blocking(env):
    await activate(env, U1, "premium")
    st = (await env.c.get("/api/home/overview", headers=tok(U1))).json()
    assert 0 <= st["score"] < 50 and st["membership"]["status"] == "active"      # usable at once
    await env.c.put(f"/api/home/{H1}/details", headers=tok(U1), json={"home_type": "apartment", "size_sqft": 1400, "service_hours": "10:00-14:00",
                                                                       "preferred_contact": "whatsapp", "access_instructions": "Call the guard"})
    for b in await env.db.home_bathrooms.find({"household_id": H1}).to_list(10):
        await env.c.put(f"/api/home/{H1}/bathrooms/{b['id']}", headers=tok(U1), json={"bathroom_type": "attached", "condition": "good"})
    after = (await env.c.get("/api/home/overview", headers=tok(U1))).json()
    assert after["score"] > st["score"] and after["profile"]["parts"]["bathrooms"] == 1.0 and after["steps"]["bathrooms"] == "done"


@pytest.mark.asyncio
async def test_asset_next_maintenance_and_alerts(env):
    await activate(env, U1, "premium")
    old = (C.today_ist() - timedelta(days=200)).isoformat()
    r = await env.c.post(f"/api/home/{H1}/assets", headers=tok(U1), json={"category": "air_conditioner", "brand": "Voltas", "last_service_on": old})
    assert r.status_code == 200
    st = (await env.c.get("/api/home/overview", headers=tok(U1))).json()
    a = st["assets"][0]
    assert a["interval_days"] == 180 and a["maintenance_state"] == "overdue" and a["next_service_on"] == (date.fromisoformat(old) + timedelta(days=180)).isoformat()
    assert [x["id"] for x in st["maintenance_alerts"]] == [a["id"]]
    today = C.today_ist().isoformat()
    done = await env.c.post(f"/api/home/{H1}/assets/{a['id']}/service", headers=tok(U1), json={"on": today, "note": "Gas refill"})
    assert done.json()["last_service_on"] == today and len(done.json()["history"]) == 2
    assert (await env.c.post(f"/api/home/{H1}/assets/{a['id']}/service", headers=tok(U1), json={"on": tomorrow(), "note": ""})).status_code == 400
    assert (await env.c.post(f"/api/home/{H1}/assets", headers=tok(U1), json={"category": "jetpack"})).status_code == 400
    assert (await env.c.post(f"/api/home/{H1}/assets", headers=tok(U1), json={"category": "other", "installed_on": "not-a-date"})).status_code == 400


# ============================================================ inspection workflow
@pytest.mark.asyncio
async def test_inspection_schedule_capacity_reschedule_and_cancel(env):
    await activate(env, U1, "gold")
    d = tomorrow(2)
    assert (await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": d, "slot": "03:33"})).status_code == 409   # not an offered slot
    ok = await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": d, "slot": "10:00"})
    assert ok.status_code == 200 and ok.json()["status"] == "scheduled"
    assert (await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": d, "slot": "14:00"})).status_code == 409    # one open inspection at a time
    iid = ok.json()["id"]
    r1 = await env.c.post(f"/api/home/{H1}/inspection/{iid}/reschedule", headers=tok(U1), json={"date": tomorrow(3), "slot": "14:00"})
    assert r1.status_code == 200 and r1.json()["reschedules"] == 1
    await env.c.post(f"/api/home/{H1}/inspection/{iid}/reschedule", headers=tok(U1), json={"date": tomorrow(4), "slot": "14:00"})
    r3 = await env.c.post(f"/api/home/{H1}/inspection/{iid}/reschedule", headers=tok(U1), json={"date": tomorrow(5), "slot": "14:00"})
    assert r3.status_code == 409                                                                   # max_reschedules (2) reached
    forced = await env.c.post(f"/api/admin/home/inspections/{iid}/reschedule", headers=tok(ADMIN), json={"date": tomorrow(5), "slot": "14:00"})
    assert forced.status_code == 200
    await env.c.post(f"/api/home/{H1}/inspection/{iid}/cancel", headers=tok(U1))
    assert (await S.entitlement(H1))["available"] == 1                                             # cancelling does not consume it


@pytest.mark.asyncio
async def test_slot_capacity_is_enforced(env):
    await activate(env, U1, "gold")
    await activate(env, U2, "gold", H2)
    await env.db.settings.update_one({"id": "global"}, {"$set": {"home_engine.inspection.capacity_per_slot": 1}}, upsert=True)
    d = tomorrow(2)
    assert (await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": d, "slot": "10:00"})).status_code == 200
    assert (await env.c.post(f"/api/home/{H2}/inspection", headers=tok(U2), json={"date": d, "slot": "10:00"})).status_code == 409


@pytest.mark.asyncio
async def test_inspection_needs_a_complete_address(env):
    await activate(env, U1, "gold")
    await env.db.households.update_one({"id": H1}, {"$set": {"pincode": ""}})
    r = await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": tomorrow(2), "slot": "10:00"})
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_full_inspection_consumes_entitlement_once_and_generates_care_plan(env):
    await activate(env, U1, "gold")
    iid = (await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": tomorrow(2), "slot": "10:00"})).json()["id"]
    assert (await env.c.post(f"/api/admin/home/inspections/{iid}/assign", headers=tok(ADMIN), json={"pro_id": PRO})).status_code == 200
    # a different professional cannot start it; the assigned one can
    assert (await env.c.post(f"/api/home/pro/inspections/{iid}/start", headers=tok(PRO2))).status_code == 404
    assert (await env.c.post(f"/api/home/pro/inspections/{iid}/start", headers=tok(PRO))).status_code == 200
    # not completable until the required checklist and profile data are in
    early = await env.c.post(f"/api/home/pro/inspections/{iid}/complete", headers=tok(PRO))
    assert early.status_code == 422 and early.json()["detail"]["missing"]
    assert (await S.entitlement(H1))["consumed"] == 0
    await full_checklist(env, H1, iid, PRO)
    done = await env.c.post(f"/api/home/pro/inspections/{iid}/complete", headers=tok(PRO))
    assert done.status_code == 200 and done.json()["status"] == "completed"
    assert await S.entitlement(H1) == {"granted": 1, "consumed": 1, "available": 0}
    again = await env.c.post(f"/api/home/pro/inspections/{iid}/complete", headers=tok(PRO))
    assert again.status_code == 409 and (await S.entitlement(H1))["consumed"] == 1                  # never consumed twice
    plan = (await env.c.get("/api/home/overview", headers=tok(U1))).json()["care_plan"]
    assert any(i.get("source") == "inspection" and "exhaust" in i["title"] for i in plan["items"])
    # the entitlement is one-time: a second booking is refused until an admin authorizes another
    assert (await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": tomorrow(3), "slot": "10:00"})).status_code == 409
    assert (await env.c.post(f"/api/admin/home/households/{H1}/extra-inspection", headers=tok(ADMIN), json={"reason": "Renovation done"})).json()["available"] == 1
    assert (await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": tomorrow(3), "slot": "10:00"})).status_code == 200


@pytest.mark.asyncio
async def test_assigned_pro_loses_access_when_inspection_closes(env):
    await activate(env, U1, "gold")
    iid = (await env.c.post(f"/api/home/{H1}/inspection", headers=tok(U1), json={"date": tomorrow(2), "slot": "10:00"})).json()["id"]
    await env.c.post(f"/api/admin/home/inspections/{iid}/assign", headers=tok(ADMIN), json={"pro_id": PRO})
    assert (await env.c.post(f"/api/home/{H1}/rooms", headers=tok(PRO), json={"type": "study"})).status_code == 200
    await env.c.post(f"/api/home/{H1}/inspection/{iid}/cancel", headers=tok(U1))
    assert (await env.c.post(f"/api/home/{H1}/rooms", headers=tok(PRO), json={"type": "study"})).status_code == 404
    assert (await env.c.delete(f"/api/home/{H1}/rooms/x", headers=tok(PRO))).status_code == 404


# ============================================================ readiness
async def make_profile_minimum(env, hid=H1, uid=U1):
    await env.c.put(f"/api/home/{hid}/details", headers=tok(uid), json={"home_type": "apartment", "size_sqft": 1200, "service_hours": "10:00-14:00",
                                                                        "preferred_contact": "whatsapp", "access_instructions": "Guard"})
    for b in await env.db.home_bathrooms.find({"household_id": hid}).to_list(10):
        await env.c.put(f"/api/home/{hid}/bathrooms/{b['id']}", headers=tok(uid), json={"bathroom_type": "attached", "condition": "good"})


@pytest.mark.asyncio
async def test_premium_becomes_ready_without_inspection_gold_does_not(env):
    await activate(env, U1, "premium")
    await activate(env, U2, "gold", H2)
    for hid, uid in ((H1, U1), (H2, U2)):
        await make_profile_minimum(env, hid, uid)
    p = (await env.c.get("/api/home/overview", headers=tok(U1))).json()
    g = (await env.c.get("/api/home/overview", headers=tok(U2))).json()
    assert p["readiness"]["ready"] and p["lifecycle"] == "operational"
    assert not g["readiness"]["ready"] and g["lifecycle"] == "inspection_pending" and "Home inspection completed (Gold)" in g["readiness"]["missing"]
    assert g["membership"]["status"] == "active"                                                   # benefits stay usable while pending


@pytest.mark.asyncio
async def test_recurring_membership_needs_schedule_preferences_before_ready(env):
    await activate(env, U1, "premium", with_visits=True)
    await make_profile_minimum(env)
    st = (await env.c.get("/api/home/overview", headers=tok(U1))).json()
    assert not st["readiness"]["ready"] and "Recurring services are configured" in st["readiness"]["missing"]
    assert (await env.c.put(f"/api/home/{H1}/schedule", headers=tok(U1), json={"weekdays": [5], "time": "10:00"})).status_code == 200
    assert (await env.c.put(f"/api/home/{H1}/schedule", headers=tok(U1), json={"weekdays": [9]})).status_code == 400
    assert (await env.c.get("/api/home/overview", headers=tok(U1))).json()["readiness"]["ready"]


@pytest.mark.asyncio
async def test_admin_mark_ready_requires_checklist_or_a_reason(env):
    await activate(env, U2, "gold", H2)
    r = await env.c.post(f"/api/admin/home/households/{H2}/ready", headers=tok(ADMIN), json={})
    assert r.status_code == 422 and r.json()["detail"]["missing"]
    assert (await env.c.post(f"/api/admin/home/households/{H2}/ready", headers=tok(ADMIN), json={"force": True, "reason": ""})).status_code == 422
    ok = await env.c.post(f"/api/admin/home/households/{H2}/ready", headers=tok(ADMIN), json={"force": True, "reason": "Verified in person by ops"})
    assert ok.status_code == 200 and ok.json()["readiness"]["forced"] and ok.json()["lifecycle"] == "operational"
    assert await env.db.audit_logs.find_one({"action": "home_marked_ready", "details.forced": True})
    assert (await env.c.post(f"/api/admin/home/households/{H2}/ready", headers=tok(U2), json={})).status_code == 403


# ============================================================ care plan, consent, schedule
@pytest.mark.asyncio
async def test_care_plan_recommends_but_never_books_or_bills(env):
    await activate(env, U1, "premium")
    await env.c.post(f"/api/home/{H1}/assets", headers=tok(U1), json={"category": "ro_purifier", "last_service_on": (C.today_ist() - timedelta(days=120)).isoformat()})
    before = (await env.db.bookings.count_documents({}), await env.db.orders.count_documents({}))
    plan = (await env.c.post(f"/api/home/{H1}/care-plan/generate", headers=tok(U1))).json()
    kinds = {(i["kind"], i["title"]) for i in plan["items"]}
    assert any(k == "maintenance" and "ro purifier" in t.lower() for k, t in kinds) and any(k == "recommended" and "Bathroom Care" in t for k, t in kinds)
    assert not any("Kitchen" in t for _, t in kinds)                                              # coming-soon services are never recommended
    assert all(i["requires_consent"] for i in plan["items"] if i["paid"])
    idx = next(i for i, it in enumerate(plan["items"]) if it["kind"] == "recommended")
    t = (await env.c.post(f"/api/home/{H1}/care-plan/items/{idx}/confirm", headers=tok(U1))).json()
    assert t["status"] == "customer_confirmed" and t["book_link"].startswith("/booking/")
    assert (await env.c.post(f"/api/home/{H1}/care-plan/items/{idx}/confirm", headers=tok(U1))).json()["id"] == t["id"]   # idempotent
    assert (await env.db.bookings.count_documents({}), await env.db.orders.count_documents({})) == before                 # nothing booked or charged
    assert (await env.c.post(f"/api/home/{H1}/care-plan/items/99/confirm", headers=tok(U1))).status_code == 404
    assert (await env.c.post(f"/api/home/{H1}/care-plan/items/{idx}/confirm", headers=tok(U2))).status_code == 404


@pytest.mark.asyncio
async def test_recurring_visits_are_proposed_or_escalated_never_blindly_booked(env):
    await activate(env, U1, "premium", with_visits=True)
    await env.c.put(f"/api/home/{H1}/schedule", headers=tok(U1), json={"weekdays": [5], "time": "10:00"})
    sat = next((C.today_ist() + timedelta(days=i)) for i in range(1, 8) if (C.today_ist() + timedelta(days=i)).weekday() == 5)
    env.free = [{"date": sat.isoformat(), "slots": [{"time": "12:00", "remaining": 2}]}]
    assert await S.propose_visits() == 1
    t = await env.db.home_visit_tasks.find_one({"kind": "recurring_visit"})
    assert t["status"] == "proposed" and t["date"] == sat.isoformat() and t["slot"] == "12:00"
    assert await S.propose_visits() == 0                                                         # no duplicate proposal for the same period
    assert await env.db.bookings.count_documents({}) == 0
    await env.db.home_visit_tasks.delete_many({})
    env.free = []                                                                                # no slot / no professional available
    assert await S.propose_visits() == 1
    assert (await env.db.home_visit_tasks.find_one({}))["status"] == "needs_scheduling" and await env.db.bookings.count_documents({}) == 0


# ============================================================ reminders
@pytest.mark.asyncio
async def test_reminders_are_deduped_capped_and_configurable(env):
    m = await activate(env, U1, "gold")
    await env.db.memberships.update_one({"id": m["id"]}, {"$set": {"start_date": (C.today_ist() - timedelta(days=10)).isoformat()}})
    await env.c.post(f"/api/home/{H1}/assets", headers=tok(U1), json={"category": "air_conditioner", "last_service_on": (C.today_ist() - timedelta(days=400)).isoformat()})
    n1 = await S.run_home_reminders()
    assert n1 == 2                                                                               # daily cap (2) holds even though 3+ reminders are due
    assert await S.run_home_reminders() == 0                                                     # same day: cap reached, nothing repeats
    notes = await env.db.notifications.find({"user_id": U1, "dedupe": {"$regex": "^home:"}}).to_list(20)
    assert len({n["dedupe"] for n in notes}) == len(notes) == 2
    nxt = C.today_ist() + timedelta(days=1)
    n2 = await S.run_home_reminders(nxt)
    assert n2 >= 1 and len(await env.db.notifications.find({"dedupe": {"$regex": "^home:"}}).to_list(50)) == len(notes) + n2
    await env.db.notifications.delete_many({})
    await env.db.settings.update_one({"id": "global"}, {"$set": {"home_engine.reminders.enabled": False}}, upsert=True)
    assert await S.run_home_reminders() == 0                                                     # admin switch


# ============================================================ admin
@pytest.mark.asyncio
async def test_admin_lists_filters_and_settings_validation(env):
    await activate(env, U1, "gold")
    await activate(env, U2, "premium", H2)
    allh = (await env.c.get("/api/admin/home/households", headers=tok(ADMIN))).json()
    assert {r["tier"] for r in allh} == {"gold", "premium"}
    pend = (await env.c.get("/api/admin/home/households?flt=inspection_pending", headers=tok(ADMIN))).json()
    assert [r["household_id"] for r in pend] == [H1]
    assert [r["household_id"] for r in (await env.c.get("/api/admin/home/households?q=u-2", headers=tok(ADMIN))).json()] == [H2]
    assert (await env.c.get("/api/admin/home/households?flt=nonsense", headers=tok(ADMIN))).status_code == 400
    assert (await env.c.put("/api/admin/home/settings", headers=tok(ADMIN), json={"nonsense": 1})).status_code == 400
    assert (await env.c.put("/api/admin/home/settings", headers=tok(ADMIN), json={"weights": {"basic": -1}})).status_code == 400
    # admin-configurable weights change the score
    before = (await env.c.get(f"/api/home/overview?household_id={H1}", headers=tok(U1))).json()["score"]
    await env.c.put("/api/admin/home/settings", headers=tok(ADMIN), json={"weights": {"basic": 100, "layout": 0, "bathrooms": 0, "kitchen": 0, "assets": 0, "preferences": 0}})
    after = (await env.c.get(f"/api/home/overview?household_id={H1}", headers=tok(U1))).json()["score"]
    assert after != before or before == 100
