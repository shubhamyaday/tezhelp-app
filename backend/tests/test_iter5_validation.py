# Iteration 5: admin plan items/products/billing validation, settings custom_membership validation, broken plan resilience
import os
import uuid
import pytest
import requests
from pymongo import MongoClient
from test_iter4_membership_flow import API, SVC, login


@pytest.fixture(scope="module")
def admin():
    return login("9028489568", "3070")


def _plan(**kw):
    p = {"name": f"TEST_Val_{uuid.uuid4().hex[:6]}", "price": 300, "gst_rate": 18, "duration_days": 30, "visits_per_cycle": 1, "active": False}
    p.update(kw)
    return p


@pytest.mark.parametrize("items", [
    [{"units": 1, "visits_per_month": 1}],                      # missing service_id
    [{"service_id": SVC, "visits_per_month": 1}],               # missing units
    [{"service_id": SVC, "units": 1}],                          # missing visits_per_month
    [{"service_id": SVC, "units": 0, "visits_per_month": 1}],   # units < 1
    ["notadict"],
])
def test_plan_items_invalid_400(admin, items):
    r = requests.post(f"{API}/admin/catalog/plans", headers=admin, json=_plan(items=items), timeout=20)
    assert r.status_code == 400, r.text
    if r.status_code == 200:
        requests.put(f"{API}/admin/catalog/plans/{r.json()['id']}", headers=admin, json={"archived": True, "active": False})


def test_plan_items_non_numeric_units_400(admin):
    r = requests.post(f"{API}/admin/catalog/plans", headers=admin, json=_plan(items=[{"service_id": SVC, "units": "abc", "visits_per_month": 1}]), timeout=20)
    if r.status_code == 200:
        requests.put(f"{API}/admin/catalog/plans/{r.json()['id']}", headers=admin, json={"archived": True, "active": False})
    assert r.status_code == 400, f"{r.status_code} {r.text[:200]}"


def test_plan_items_unknown_service_rejected(admin):
    r = requests.post(f"{API}/admin/catalog/plans", headers=admin, json=_plan(items=[{"service_id": "nope-" + uuid.uuid4().hex, "units": 1, "visits_per_month": 1}]), timeout=20)
    if r.status_code == 200:
        requests.put(f"{API}/admin/catalog/plans/{r.json()['id']}", headers=admin, json={"archived": True, "active": False})
    assert r.status_code == 400, f"unknown service_id accepted: {r.status_code}"


@pytest.mark.parametrize("products", [[{"id": "x"}], [{"name": "Y"}], ["str"]])
def test_plan_products_invalid_400(admin, products):
    r = requests.post(f"{API}/admin/catalog/plans", headers=admin, json=_plan(products=products), timeout=20)
    assert r.status_code == 400, r.text


def test_plan_billing_invalid_400(admin):
    r = requests.post(f"{API}/admin/catalog/plans", headers=admin, json=_plan(billing="weekly"), timeout=20)
    assert r.status_code == 400, r.text


def test_plan_update_items_invalid_400_and_valid_ok(admin):
    p = requests.post(f"{API}/admin/catalog/plans", headers=admin, json=_plan(billing="upfront", items=[{"service_id": SVC, "units": 1, "visits_per_month": 1}]), timeout=20)
    assert p.status_code == 200, p.text
    pid = p.json()["id"]
    try:
        assert p.json()["billing"] == "upfront"
        bad = requests.put(f"{API}/admin/catalog/plans/{pid}", headers=admin, json={"items": [{"service_id": SVC}]}, timeout=20)
        assert bad.status_code == 400
        got = [x for x in requests.get(f"{API}/admin/catalog/plans", headers=admin, timeout=20).json() if x["id"] == pid][0]
        assert got["items"][0]["units"] == 1
    finally:
        requests.put(f"{API}/admin/catalog/plans/{pid}", headers=admin, json={"active": False, "archived": True}, timeout=20)


@pytest.mark.parametrize("cm", [
    "notanobject",
    {"frequencies": [{"key": "x", "label": "X"}]},
    {"commitments": [{"label": "1m"}]},
    {"products": [{"id": "p"}]},
    {"complimentary": [{"description": "no name"}]},
    {"frequencies": "notalist"},
])
def test_settings_custom_membership_invalid_400(admin, cm):
    before = requests.get(f"{API}/admin/settings", headers=admin, timeout=20).json().get("custom_membership")
    r = requests.put(f"{API}/admin/settings", headers=admin, json={"custom_membership": cm}, timeout=20)
    assert r.status_code == 400, r.text
    after = requests.get(f"{API}/admin/settings", headers=admin, timeout=20).json().get("custom_membership")
    assert before == after


def test_broken_plan_does_not_break_catalog():
    from dotenv import load_dotenv
    load_dotenv("/app/backend/.env")  # values are never printed
    url = os.environ.get("MONGO_URL")
    db_name = os.environ.get("DB_NAME")
    if not url or not db_name:
        pytest.skip("MONGO_URL/DB_NAME not in env")
    db = MongoClient(url)[db_name]
    pid = "TEST_broken_" + uuid.uuid4().hex
    db.plans.insert_one({"id": pid, "name": "TEST_Broken", "active": True, "sort": 999, "price": "abc",
                         "items": [{"service_id": SVC, "units": "x", "visits_per_month": None}]})
    try:
        r = requests.get(f"{API}/catalog/plans", timeout=20)
        assert r.status_code == 200, r.text[:200]
        assert pid not in [p["id"] for p in r.json()]
    finally:
        db.plans.delete_one({"id": pid})
