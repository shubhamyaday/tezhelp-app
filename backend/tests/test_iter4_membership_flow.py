import pytest
pytestmark = pytest.mark.skip(reason="custom/visit-based memberships retired in favour of the single ₹99 membership")
# Iteration 4: membership builder/quote/purchase, catalog plans, units booking quote, admin plans & settings
import os
import uuid
import pytest
import requests

def _base():
    url = os.environ.get("EXPO_BACKEND_URL") or os.environ.get("EXPO_PUBLIC_BACKEND_URL")
    if not url:
        for ln in open("/app/frontend/.env"):
            if ln.startswith("EXPO_PUBLIC_BACKEND_URL="):
                url = ln.split("=", 1)[1].strip().strip('"')
    return url.rstrip("/")

BASE = _base()
API = f"{BASE}/api"
SVC = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"  # Bathroom Care (seeded)


def login(ident, pin):
    r = requests.post(f"{API}/auth/login", json={"identifier": ident, "pin": pin}, timeout=20)
    if r.status_code != 200:
        pytest.skip(f"login failed {ident}: {r.status_code} {r.text}")
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def admin():
    return login("9028489568", "3070")


@pytest.fixture(scope="module")
def member():
    return login("+12015550142", "1234")


@pytest.fixture(scope="module")
def nonmember():
    return login("tester@example.com", "1111")


@pytest.fixture(scope="module")
def nm_hh(nonmember):
    """TEST_ household for the non-member; archived on teardown."""
    r = requests.post(f"{API}/households", headers=nonmember, json={"name": "TEST_Home", "flat": "T-1", "society": "TEST Society", "locality": "TEST Locality"}, timeout=20)
    assert r.status_code == 200, r.text
    yield r.json()["id"]
    requests.delete(f"{API}/households/{r.json()['id']}", headers=nonmember, timeout=20)


@pytest.fixture(scope="module")
def test_service(admin):
    """Temporary TEST_ service so multi-item custom quotes can be checked; deactivated on teardown."""
    r = requests.post(f"{API}/admin/catalog/services", headers=admin, json={
        "name": "TEST_Kitchen", "price": 200, "gst_rate": 18, "unit_label": "kitchen", "min_units": 1, "max_units": 3,
        "category": "Kitchen", "duration_mins": 60}, timeout=20)
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    yield sid
    requests.put(f"{API}/admin/catalog/services/{sid}", headers=admin, json={"active": False}, timeout=20)


def q(cfg=None, plan_id=None):
    return requests.post(f"{API}/memberships/quote", json={"plan_id": plan_id, "config": cfg}, timeout=20)


def cfg(items, months=1, billing="monthly", products=None):
    return {"items": items, "commitment_months": months, "billing": billing, "product_ids": products or []}


# ---- builder
def test_builder_options():
    r = requests.get(f"{API}/memberships/builder", timeout=20)
    assert r.status_code == 200
    d = r.json()
    for k in ("services", "frequencies", "commitments", "billing", "products", "complimentary"):
        assert k in d, k
    assert any(s["id"] == SVC for s in d["services"])
    assert {f["key"] for f in d["frequencies"]} >= {"monthly", "fortnightly", "weekly"}


# ---- custom quote
def test_quote_frequency_change_only_affects_item(test_service):
    a = q(cfg([{"service_id": SVC, "units": 1, "frequency": "monthly"}, {"service_id": test_service, "units": 1, "frequency": "monthly"}])).json()
    b = q(cfg([{"service_id": SVC, "units": 1, "frequency": "monthly"}, {"service_id": test_service, "units": 1, "frequency": "weekly"}])).json()
    assert a["lines"][0]["amount"] == b["lines"][0]["amount"] == 338
    assert a["lines"][1]["amount"] == 200 and b["lines"][1]["amount"] == 800
    assert a["entitlements"][1]["visits_total"] == 1 and b["entitlements"][1]["visits_total"] == 4
    assert b["entitlements"][0]["visits_total"] == 1


def test_quote_units_recalc():
    a = q(cfg([{"service_id": SVC, "units": 1, "frequency": "monthly"}])).json()
    b = q(cfg([{"service_id": SVC, "units": 3, "frequency": "monthly"}])).json()
    assert b["lines"][0]["amount"] == 3 * a["lines"][0]["amount"]
    assert b["entitlements"][0]["units_per_visit"] == 3
    assert b["due_today"] > a["due_today"]


def test_quote_commitment_discount_and_billing():
    it = [{"service_id": SVC, "units": 2, "frequency": "fortnightly"}]
    m1 = q(cfg(it, 1)).json()
    m3 = q(cfg(it, 3, "monthly")).json()
    u3 = q(cfg(it, 3, "upfront")).json()
    gross1 = m1["lines"][0]["amount"]
    assert m1["discount"] == round(gross1 * 0.10, 2)  # member discount only
    assert m3["discount"] == round(gross1 * 0.15, 2)  # +5% commitment
    assert m3["future_payments"] == round(m3["due_today"] * 2, 2) and m3["future_note"]
    assert u3["future_payments"] == 0
    assert u3["lines"][0]["amount"] == gross1 * 3
    assert u3["discount"] == round(gross1 * 3 * 0.18, 2)  # +3% upfront
    assert u3["entitlements"][0]["visits_total"] == 6


def test_quote_complimentary_threshold():
    low = q(cfg([{"service_id": SVC, "units": 1, "frequency": "monthly"}])).json()  # 338/mo
    high = q(cfg([{"service_id": SVC, "units": 2, "frequency": "monthly"}])).json()  # 676/mo
    assert low["complimentary"] == []
    assert any(c["name"] == "Kitchen Care" for c in high["complimentary"])


@pytest.mark.parametrize("bad", [
    cfg([{"service_id": "nope", "units": 1, "frequency": "monthly"}]),
    cfg([{"service_id": SVC, "units": 1, "frequency": "daily"}]),
    cfg([{"service_id": SVC, "units": 1, "frequency": "monthly"}], months=7),
    cfg([{"service_id": SVC, "units": 1, "frequency": "monthly"}], billing="weekly"),
    cfg([{"service_id": SVC, "units": 9, "frequency": "monthly"}]),
    cfg([]),
])
def test_quote_invalid_400(bad):
    r = q(bad)
    assert r.status_code == 400, r.text
    assert r.json().get("detail")


# ---- catalog plans
def test_catalog_plans_include_quote():
    r = requests.get(f"{API}/catalog/plans", timeout=20)
    assert r.status_code == 200
    plans = r.json()
    assert plans, "no published plans"
    for p in plans:
        assert "quote" in p and p["quote"]["due_today"] > 0 and isinstance(p["quote"]["entitlements"], list)
    pq = q(plan_id=plans[0]["id"]).json()
    assert pq["plan_id"] == plans[0]["id"] and "entitlements" in pq and pq["due_today"] > 0


def test_admin_plan_publish_archive(admin):
    body = {"name": "TEST_Plan", "price": 999, "gst_rate": 18, "duration_days": 30, "visits_per_cycle": 2, "active": False,
            "items": [{"service_id": SVC, "units": 2, "visits_per_month": 2}], "commitment_months": 3, "billing": "monthly",
            "customizable": False, "discount_pct": 5, "products": []}
    r = requests.post(f"{API}/admin/catalog/plans", headers=admin, json=body, timeout=20)
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    try:
        assert r.json()["items"][0]["units"] == 2 and r.json()["commitment_months"] == 3
        ids = lambda: [p["id"] for p in requests.get(f"{API}/catalog/plans", timeout=20).json()]
        assert pid not in ids()
        assert q(plan_id=pid).status_code == 404
        requests.put(f"{API}/admin/catalog/plans/{pid}", headers=admin, json={"active": True}, timeout=20)
        assert pid in ids()
        pq = q(plan_id=pid).json()
        assert pq["entitlements"][0]["units_per_visit"] == 2 and pq["entitlements"][0]["visits_total"] == 2
        assert pq["due_today"] == round(999 * 1.18, 2) and pq["future_payments"] == round(pq["due_today"] * 2, 2)
        requests.put(f"{API}/admin/catalog/plans/{pid}", headers=admin, json={"archived": True}, timeout=20)
        assert pid not in ids()
    finally:
        requests.put(f"{API}/admin/catalog/plans/{pid}", headers=admin, json={"archived": True, "active": False}, timeout=20)


def test_admin_plan_malformed_items_rejected(admin):
    """Malformed items JSON should be rejected (else /catalog/plans can 500 once published)."""
    r = requests.post(f"{API}/admin/catalog/plans", headers=admin, json={
        "name": "TEST_BadPlan", "price": 100, "duration_days": 30, "visits_per_cycle": 1, "active": False,
        "items": [{"units": 1}]}, timeout=20)
    if r.status_code == 200:
        requests.put(f"{API}/admin/catalog/plans/{r.json()['id']}", headers=admin, json={"archived": True, "active": False}, timeout=20)
    assert r.status_code == 400, f"accepted malformed items: {r.status_code}"


# ---- settings custom_membership
def test_settings_custom_membership_changes_builder(admin):
    orig = requests.get(f"{API}/admin/settings", headers=admin, timeout=20).json().get("custom_membership") or {}
    new = {**orig, "frequencies": [{"key": "monthly", "label": "Once a month", "visits_per_month": 1},
                                   {"key": "TEST_daily", "label": "TEST daily", "visits_per_month": 30}]}
    try:
        r = requests.put(f"{API}/admin/settings", headers=admin, json={"custom_membership": new}, timeout=20)
        assert r.status_code == 200
        b = requests.get(f"{API}/memberships/builder", timeout=20).json()
        assert [f["key"] for f in b["frequencies"]] == ["monthly", "TEST_daily"]
    finally:
        requests.put(f"{API}/admin/settings", headers=admin, json={"custom_membership": orig}, timeout=20)
    assert requests.get(f"{API}/memberships/builder", timeout=20).json()["frequencies"][-1]["key"] == "weekly" or orig


# ---- purchase
def test_purchase_nonmember(nonmember, nm_hh):
    c = cfg([{"service_id": SVC, "units": 1, "frequency": "monthly"}])
    r = requests.post(f"{API}/memberships/purchase", headers=nonmember, json={"config": c, "household_id": "bogus", "idempotency_key": uuid.uuid4().hex}, timeout=20)
    assert r.status_code == 404
    r = requests.post(f"{API}/memberships/purchase", headers=nonmember, json={"config": c, "household_id": nm_hh, "idempotency_key": uuid.uuid4().hex}, timeout=20)
    # iter6: Razorpay configured -> monthly billing returns an autopay subscription
    assert r.status_code == 200, r.text
    assert r.json()["payment"]["subscription_id"].startswith("sub_")
    assert requests.get(f"{API}/membership", headers=nonmember, timeout=20).json()["membership"] is None


def test_purchase_requires_auth():
    assert requests.post(f"{API}/memberships/purchase", json={"household_id": "x", "idempotency_key": "12345678"}, timeout=20).status_code == 401


def test_purchase_member_duplicate_409(member):
    hh = requests.get(f"{API}/households", headers=member, timeout=20).json()
    c = cfg([{"service_id": SVC, "units": 1, "frequency": "monthly"}])
    r = requests.post(f"{API}/memberships/purchase", headers=member, json={"config": c, "household_id": hh[0]["id"], "idempotency_key": uuid.uuid4().hex}, timeout=20)
    assert r.status_code == 409, r.text


# ---- booking quote units
def test_member_units_extra_charged(member):
    m = requests.get(f"{API}/membership", headers=member, timeout=20).json()["membership"]
    r = requests.post(f"{API}/bookings/quote", headers=member, json={"service_id": SVC, "household_id": m["household_id"], "units": 3}, timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["covered"] is True
    names = [l["name"] for l in d["lines"]]
    assert any(n.startswith("Bathroom Care · 1") for n in names), names
    extra = [l for l in d["lines"] if "Extra bathroom(s)" in l["name"]]
    assert extra and extra[0].get("qty", extra[0].get("quantity")) == 2, d["lines"]
    assert d["total"] > 0


def test_nonmember_units_bounds(nonmember, nm_hh):
    base = {"service_id": SVC, "household_id": nm_hh}
    ok = requests.post(f"{API}/bookings/quote", headers=nonmember, json={**base, "units": 6}, timeout=20)
    assert ok.status_code == 200 and ok.json()["covered"] is False and ok.json()["units"] == 6
    assert requests.post(f"{API}/bookings/quote", headers=nonmember, json={**base, "units": 7}, timeout=20).status_code == 400
    assert requests.post(f"{API}/bookings/quote", headers=nonmember, json={**base, "units": 0}, timeout=20).status_code in (400, 422)


def test_member_covered_booking_confirms_direct(member):
    m = requests.get(f"{API}/membership", headers=member, timeout=20).json()["membership"]
    av = requests.get(f"{API}/catalog/availability/{SVC}", headers=member, timeout=20).json()
    days = av.get("days", av) if isinstance(av, dict) else av
    slot = None
    for d in days:
        for s in d.get("slots", []):
            if s.get("available", True) and d["date"] <= m["end_date"]:
                slot = (d["date"], s.get("time") or s.get("slot")); break
        if slot:
            break
    if not slot:
        pytest.skip(f"no slot: {str(av)[:200]}")
    r = requests.post(f"{API}/bookings", headers=member, json={"service_id": SVC, "household_id": m["household_id"], "units": 1,
                      "date": slot[0], "slot": slot[1], "idempotency_key": uuid.uuid4().hex}, timeout=20)
    assert r.status_code == 200, r.text
    b = r.json().get("booking", r.json())
    try:
        assert b["status"] == "confirmed" and b["covered"] is True and r.json().get("payment") in (None, {})
    finally:
        requests.post(f"{API}/bookings/{b['id']}/cancel", headers=member, json={"reason": "TEST cleanup"}, timeout=20)
