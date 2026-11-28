import pytest
pytestmark = pytest.mark.skip(reason="custom/visit-based memberships retired in favour of the single ₹99 membership")
# Iteration 4: admin-assigned membership on an items-only plan (no legacy included_service_ids) must cover bookings
import random
import uuid
import requests
from test_iter4_membership_flow import API, SVC, login


def test_admin_assigned_items_only_plan_covers_booking():
    admin = login("9028489568", "3070")
    mobile = f"98{random.randint(10000000, 99999999)}"
    c = requests.post(f"{API}/admin/customers", headers=admin, json={"name": "TEST_ItemsPlan User", "mobile": mobile}, timeout=20)
    assert c.status_code == 200, c.text
    cid = c.json().get("id") or c.json().get("customer", {}).get("id")
    code = requests.post(f"{API}/admin/customers/{cid}/invite", headers=admin, timeout=20).json()["code"]
    r = requests.post(f"{API}/auth/set-pin", json={"identifier": mobile, "code": code, "pin": "4826", "confirm_pin": "4826"}, timeout=20)
    assert r.status_code == 200, r.text
    tok = {"Authorization": f"Bearer {r.json()['token']}"}
    hh = requests.post(f"{API}/households", headers=tok, json={"name": "TEST_H", "flat": "T-3", "society": "TEST Soc", "locality": "TEST Loc"}, timeout=20).json()
    p = requests.post(f"{API}/admin/catalog/plans", headers=admin, json={
        "name": "TEST_ItemsOnly", "price": 500, "gst_rate": 18, "duration_days": 30, "visits_per_cycle": 1, "active": True,
        "included_service_ids": [], "items": [{"service_id": SVC, "units": 2, "visits_per_month": 2}]}, timeout=20).json()
    mid = None
    try:
        m = requests.post(f"{API}/admin/memberships", headers=admin, json={"user_id": cid, "household_id": hh["id"], "plan_id": p["id"]}, timeout=20)
        assert m.status_code == 200, m.text
        mid = m.json()["id"]
        assert m.json()["entitlements"][0]["units_per_visit"] == 2
        q = requests.post(f"{API}/bookings/quote", headers=tok, json={"service_id": SVC, "household_id": hh["id"], "units": 2}, timeout=20)
        assert q.status_code == 200, q.text
        assert q.json()["covered"] is True, q.json()["membership_note"]
    finally:
        requests.put(f"{API}/admin/catalog/plans/{p['id']}", headers=admin, json={"active": False, "archived": True}, timeout=20)
        if mid:
            requests.post(f"{API}/admin/memberships/{mid}/action", headers=admin, json={"action": "cancel"}, timeout=20)
