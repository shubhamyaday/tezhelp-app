"""Iteration 16 (live, read-only): GitHub merge - booking series route order, catalog plans, admin member tags, regressions."""
import os
import pytest
import requests

BASE_URL = os.environ.get("EXPO_PUBLIC_BACKEND_URL").rstrip("/")


def login(identifier, pin):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"identifier": identifier, "pin": pin}, timeout=20)
    if r.status_code != 200:
        pytest.skip(f"login failed for {identifier}: {r.status_code} {r.text}")
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def admin_h():
    return login("9028489568", "3070")


@pytest.fixture(scope="module")
def member_h():
    return login("+12015550142", "1234")


@pytest.fixture(scope="module")
def partner_h():
    return login("9000011122", "4321")


# Catalog plans (public)
def test_catalog_plans_public_has_99_and_no_drafts():
    r = requests.get(f"{BASE_URL}/api/catalog/plans", timeout=20)
    assert r.status_code == 200
    plans = r.json()
    assert isinstance(plans, list) and plans
    names = [p.get("name", "") for p in plans]
    print("public plans:", [(p.get("name"), p.get("price"), p.get("active")) for p in plans])
    assert any(float(p.get("price") or 0) == 99 for p in plans)
    assert not any("premium" in n.lower() or "gold" in n.lower() for n in names), "draft plans leaked to public catalog"
    assert all("_id" not in p for p in plans)


# Booking series route order fix
def test_series_requires_auth():
    r = requests.get(f"{BASE_URL}/api/bookings/series", timeout=20)
    assert r.status_code == 401, r.text


def test_series_list_for_member(member_h):
    r = requests.get(f"{BASE_URL}/api/bookings/series", headers=member_h, timeout=20)
    assert r.status_code == 200, r.text
    assert isinstance(r.json(), list)


def test_series_unknown_id_404(member_h):
    r = requests.get(f"{BASE_URL}/api/bookings/series/does-not-exist", headers=member_h, timeout=20)
    assert r.status_code == 404


def test_booking_by_id_still_works(member_h):
    r = requests.get(f"{BASE_URL}/api/bookings", headers=member_h, timeout=20)
    assert r.status_code == 200
    d = r.json()
    items = d if isinstance(d, list) else (d.get("items") or d.get("upcoming", []) + d.get("past", []))
    if not items:
        pytest.skip("member has no bookings")
    bid = items[0]["id"]
    r2 = requests.get(f"{BASE_URL}/api/bookings/{bid}", headers=member_h, timeout=20)
    assert r2.status_code == 200 and r2.json().get("id", bid) == bid


# Quote endpoint exposes repeat info (no booking created)
def test_quote_weekly_recurring(member_h):
    svcs = requests.get(f"{BASE_URL}/api/catalog/services", timeout=20).json()
    hh = requests.get(f"{BASE_URL}/api/households", headers=member_h, timeout=20)
    if hh.status_code != 200 or not hh.json():
        pytest.skip("no household")
    hid = hh.json()[0]["id"]
    svc = next((s for s in svcs if s.get("allow_repeat") is not False and not s.get("coming_soon")), None)
    r = requests.post(f"{BASE_URL}/api/bookings/quote", headers=member_h,
                      json={"service_id": svc["id"], "household_id": hid, "frequency": "weekly"}, timeout=20)
    assert r.status_code == 200, r.text
    assert r.json()["recurring"]["visits_per_month"] == 4
    r2 = requests.post(f"{BASE_URL}/api/bookings/quote", headers=member_h,
                       json={"service_id": svc["id"], "household_id": hid, "frequency": "biweekly"}, timeout=20)
    assert r2.status_code == 200 and r2.json()["recurring"]["visits_per_month"] == 2


# Admin lists with member flags
def test_admin_bookings_member_flag(admin_h):
    r = requests.get(f"{BASE_URL}/api/admin/bookings", headers=admin_h, timeout=30)
    assert r.status_code == 200, r.text
    data = r.json()
    items = data if isinstance(data, list) else data.get("items", [])
    assert items and all("member" in b for b in items)
    print("member bookings:", sum(1 for b in items if b["member"]), "/", len(items))
    assert any(b["member"] for b in items)


def test_admin_customers_member(admin_h):
    r = requests.get(f"{BASE_URL}/api/admin/customers", headers=admin_h, timeout=30)
    assert r.status_code == 200, r.text
    data = r.json()
    items = data if isinstance(data, list) else data.get("items", [])
    assert items and any(u.get("membership") for u in items)
    rm = requests.get(f"{BASE_URL}/api/admin/customers", params={"who": "member"}, headers=admin_h, timeout=30)
    assert rm.status_code == 200
    mi = rm.json() if isinstance(rm.json(), list) else rm.json().get("items", [])
    assert mi and all(u.get("membership") for u in mi)


def test_admin_endpoints_forbidden_for_customer(member_h):
    assert requests.get(f"{BASE_URL}/api/admin/bookings", headers=member_h, timeout=20).status_code in (401, 403)


# Admin plan editor data: Premium & Gold drafts
def test_admin_plans_drafts(admin_h):
    r = requests.get(f"{BASE_URL}/api/admin/catalog/plans", headers=admin_h, timeout=20)
    assert r.status_code == 200
    plans = r.json()
    print("admin plans:", [(p.get("name"), p.get("price"), p.get("active"), p.get("archived")) for p in plans])
    for tier in ("premium", "gold"):
        hits = [p for p in plans if tier in p.get("name", "").lower() or (p.get("home") or {}).get("tier") == tier]
        assert hits, f"{tier} plan missing"
        assert all(not p.get("active") for p in hits), f"{tier} should be unpublished"


# Regressions
def test_payments_history(member_h):
    r = requests.get(f"{BASE_URL}/api/payments", headers=member_h, timeout=20)
    assert r.status_code == 200, r.text


def test_partner_login_and_me(partner_h):
    r = requests.get(f"{BASE_URL}/api/me", headers=partner_h, timeout=20)
    assert r.status_code == 200 and r.json().get("role", r.json().get("user", {}).get("role")) == "partner"
