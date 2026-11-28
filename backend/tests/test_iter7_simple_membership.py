# Iteration 7: simple ₹99/month membership, member prices, platform fee, coming-soon services, admin settings
import uuid

import pytest
import requests

from tests.test_iter6_razorpay_autopay import API, DB, hook, login

BATH = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"  # Bathroom Care (338 / member 249)
STATE = {}


def r2(x):
    return round(x + 1e-9, 2)


@pytest.fixture(scope="module")
def admin():
    return login("9028489568", "3070")


@pytest.fixture(scope="module")
def member():
    return login("+12015550142", "1234")


@pytest.fixture(scope="module")
def nm():
    h = login("tester@example.com", "1111")
    if requests.get(f"{API}/membership", headers=h, timeout=20).json().get("membership"):
        pytest.skip("tester@example.com already has an active membership")
    return h


@pytest.fixture(scope="module")
def hh(nm, admin):
    r = requests.post(f"{API}/households", headers=nm, json={"name": "TEST_SimpleHome", "flat": "T-7", "society": "TEST Society", "locality": "TEST Locality"}, timeout=20)
    assert r.status_code == 200, r.text
    yield r.json()["id"]
    # cleanup: cancel autopay + memberships created, archive household, restore fee/services
    requests.post(f"{API}/memberships/autopay/cancel", headers=nm, timeout=30)
    for mid in STATE.get("membership_ids", []):
        DB.memberships.update_one({"id": mid}, {"$set": {"status": "cancelled"}})
    requests.delete(f"{API}/households/{r.json()['id']}", headers=nm, timeout=20)
    requests.put(f"{API}/admin/settings", headers=admin, json={"platform_fee": 49}, timeout=20)


def quote(h, hid, sid=BATH):
    return requests.post(f"{API}/bookings/quote", headers=h, json={"service_id": sid, "household_id": hid, "units": 1}, timeout=20)


class TestCatalog:
    def test_services_member_price_and_coming_soon(self):
        s = requests.get(f"{API}/catalog/services", timeout=20).json()
        bath = next(x for x in s if x["id"] == BATH)
        assert bath["member_price"] == 249 and bath["price"] == 338 and bath["coming_soon"] is False
        soon = {x["name"] for x in s if x["coming_soon"]}
        assert {"Kitchen Care", "Laundry", "Home Reset", "Cook Services"} <= soon
        STATE["soon_id"] = next(x["id"] for x in s if x["name"] == "Cook Services")

    def test_plans_only_simple(self):
        p = requests.get(f"{API}/catalog/plans", timeout=20).json()
        assert len(p) == 1 and p[0]["simple"] is True and p[0]["price"] == 99
        assert p[0]["quote"]["due_today"] == 99.0 and p[0]["quote"]["billing"] == "monthly"
        assert len(p[0]["benefits"]) == 4
        STATE["plan_id"] = p[0]["id"]


class TestQuotesAndFlow:
    def test_nonmember_quote_has_platform_fee(self, nm, hh):
        q = quote(nm, hh)
        assert q.status_code == 200, q.text
        d = q.json()
        fee = [l for l in d["lines"] if l["name"] == "Platform fee"]
        assert len(fee) == 1 and fee[0]["amount"] == 49
        assert d["is_member"] is False and d["member_total"] == r2(249 * 1.18)
        assert d["member_savings"] > 0 and d["total"] == r2(338 * 1.18 + 49 * 1.18)
        print("non-member total", d["total"], "member_total", d["member_total"], "savings", d["member_savings"])

    def test_coming_soon_not_bookable(self, nm, hh):
        sid = STATE["soon_id"]
        assert quote(nm, hh, sid).status_code == 404
        b = requests.post(f"{API}/bookings", headers=nm, json={"service_id": sid, "household_id": hh, "date": "2030-01-01", "slot": "10:00",
                                                                "idempotency_key": f"TEST_{uuid.uuid4().hex}"}, timeout=20)
        assert b.status_code == 404
        assert requests.get(f"{API}/catalog/services/{sid}", timeout=20).status_code == 404

    def test_admin_platform_fee_changes_quote(self, admin, nm, hh):
        r = requests.put(f"{API}/admin/settings", headers=admin, json={"platform_fee": 25}, timeout=20)
        assert r.status_code == 200 and r.json()["platform_fee"] == 25
        assert requests.get(f"{API}/app-config", timeout=20).json()["platform_fee"] == 25
        fee = next(l for l in quote(nm, hh).json()["lines"] if l["name"] == "Platform fee")
        assert fee["amount"] == 25
        r = requests.put(f"{API}/admin/settings", headers=admin, json={"platform_fee": 49}, timeout=20)
        assert r.json()["platform_fee"] == 49

    @pytest.mark.parametrize("bad", ["abc", -5, 99999, None])
    def test_admin_invalid_fee(self, admin, bad):
        r = requests.put(f"{API}/admin/settings", headers=admin, json={"platform_fee": bad}, timeout=20)
        assert r.status_code == 400, f"{bad!r} -> {r.status_code}"

    def test_admin_service_member_price_and_coming_soon(self, admin, nm, hh):
        r = requests.put(f"{API}/admin/catalog/services/{BATH}", headers=admin, json={"member_price": 239}, timeout=20)
        assert r.status_code == 200, r.text
        assert next(x for x in requests.get(f"{API}/catalog/services", timeout=20).json() if x["id"] == BATH)["member_price"] == 239
        assert quote(nm, hh).json()["member_total"] == r2(239 * 1.18)
        requests.put(f"{API}/admin/catalog/services/{BATH}", headers=admin, json={"member_price": 249}, timeout=20)
        sid = STATE["soon_id"]
        r = requests.put(f"{API}/admin/catalog/services/{sid}", headers=admin, json={"coming_soon": False}, timeout=20)
        assert r.status_code == 200
        assert sid not in [x["id"] for x in requests.get(f"{API}/catalog/services", timeout=20).json()]
        requests.put(f"{API}/admin/catalog/services/{sid}", headers=admin, json={"coming_soon": True}, timeout=20)
        assert sid in [x["id"] for x in requests.get(f"{API}/catalog/services", timeout=20).json()]

    def test_admin_edit_plan_copy(self, admin):
        pid = STATE["plan_id"]
        orig = requests.get(f"{API}/catalog/plans", timeout=20).json()[0]
        new_b = orig["benefits"][:3] + ["TEST Benefit — TEST description"]
        r = requests.put(f"{API}/admin/catalog/plans/{pid}", headers=admin, json={"headline": "TEST_Headline", "benefits": new_b}, timeout=20)
        assert r.status_code == 200, r.text
        p = requests.get(f"{API}/catalog/plans", timeout=20).json()[0]
        restore = requests.put(f"{API}/admin/catalog/plans/{pid}", headers=admin, json={"headline": orig["headline"], "benefits": orig["benefits"]}, timeout=20)
        assert restore.status_code == 200
        assert p["headline"] == "TEST_Headline" and p["benefits"][-1] == "TEST Benefit — TEST description"
        assert p["quote"]["due_today"] == 99.0  # price untouched

    def test_legacy_member_quote(self, member):
        hhs = requests.get(f"{API}/households", headers=member, timeout=20).json()
        d = quote(member, hhs[0]["id"]).json()
        assert d["is_member"] is True and not any(l["name"] == "Platform fee" for l in d["lines"])
        print("legacy covered:", d["covered"], d["membership_note"], d["total"])

    def test_purchase_simple_plan_autopay(self, nm, hh):
        r = requests.post(f"{API}/memberships/purchase", headers=nm, json={"plan_id": STATE["plan_id"], "household_id": None,
                                                                           "idempotency_key": f"TEST_{uuid.uuid4().hex}"}, timeout=40)
        assert r.status_code == 200, r.text
        pay = r.json()["payment"]
        assert pay["subscription_id"].startswith("sub_")
        STATE["sub_id"] = pay["subscription_id"]
        print("payment keys", sorted(pay))

    def test_webhook_activates(self, nm, hh):
        r = hook("subscription.charged", STATE["sub_id"], payment_id=f"pay_TEST{uuid.uuid4().hex[:10]}")
        assert r.status_code == 200, r.text
        m = requests.get(f"{API}/membership", headers=nm, timeout=20).json()["membership"]
        assert m and m["status"] == "active" and m["plan_id"] == STATE["plan_id"]
        assert (m.get("autopay") or {}).get("status") == "active"
        STATE.setdefault("membership_ids", []).append(m["id"])
        print("membership end", m["end_date"], "household", m.get("household_id"))

    def test_member_quote_after_activation(self, nm, hh):
        d = quote(nm, hh).json()
        assert d["is_member"] is True
        assert not any(l["name"] == "Platform fee" for l in d["lines"])
        assert d["lines"][0]["amount"] == 249 and d["total"] == r2(249 * 1.18)
        assert d["covered"] is False

    def test_second_purchase_conflict(self, nm, hh):
        r = requests.post(f"{API}/memberships/purchase", headers=nm, json={"plan_id": STATE["plan_id"], "household_id": None,
                                                                           "idempotency_key": f"TEST_{uuid.uuid4().hex}"}, timeout=40)
        assert r.status_code == 409, r.text

    def test_cancel_autopay(self, nm, hh):
        r = requests.post(f"{API}/memberships/autopay/cancel", headers=nm, timeout=40)
        assert r.status_code == 200, r.text
        m = requests.get(f"{API}/membership", headers=nm, timeout=20).json()["membership"]
        assert m["status"] == "active" and m["autopay"]["status"] == "cancelled"
