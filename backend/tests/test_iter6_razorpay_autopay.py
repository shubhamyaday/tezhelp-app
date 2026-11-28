import pytest
pytestmark = pytest.mark.skip(reason="custom memberships retired; ₹99 autopay covered by test_iter7_simple_membership.py")
# Iteration 6: Razorpay one-time orders, membership autopay (subscriptions), webhook activation/renewal/halt, autopay cancel
import hashlib
import hmac
import json
import os
import uuid
from datetime import date, timedelta

import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient


def _base():
    url = os.environ.get("EXPO_BACKEND_URL") or os.environ.get("EXPO_PUBLIC_BACKEND_URL")
    if not url:
        for ln in open("/app/frontend/.env"):
            if ln.startswith("EXPO_PUBLIC_BACKEND_URL="):
                url = ln.split("=", 1)[1].strip().strip('"')
    return url.rstrip("/")


API = f"{_base()}/api"
SVC = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"  # Bathroom Care (seeded)
_ENV = dotenv_values("/app/backend/.env")  # never printed
WH_SECRET = os.environ.get("RAZORPAY_WEBHOOK_SECRET") or _ENV.get("RAZORPAY_WEBHOOK_SECRET")
DB = MongoClient(_ENV["MONGO_URL"])[_ENV["DB_NAME"]]
STATE = {}


def login(ident, pin):
    r = requests.post(f"{API}/auth/login", json={"identifier": ident, "pin": pin}, timeout=20)
    if r.status_code != 200:
        pytest.skip(f"login failed {ident}: {r.status_code}")
    return {"Authorization": f"Bearer {r.json()['token']}"}


def cfg(months=1, billing="monthly"):
    return {"items": [{"service_id": SVC, "units": 1, "frequency": "monthly"}], "commitment_months": months, "billing": billing, "product_ids": []}


def hook(event, sub_id, payment_id=None, event_id=None, secret=None, extra=None):
    body = {"event": event, "payload": {"subscription": {"entity": {"id": sub_id, "paid_count": (extra or {}).get("paid_count", 1)}}}}
    if payment_id:
        body["payload"]["payment"] = {"entity": {"id": payment_id, "amount": 100, "status": "captured"}}
    raw = json.dumps(body).encode()
    sig = hmac.new((secret or WH_SECRET).encode(), raw, hashlib.sha256).hexdigest()
    return requests.post(f"{API}/webhooks/razorpay", data=raw, timeout=20, headers={
        "Content-Type": "application/json", "X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": event_id or f"evt_TEST_{uuid.uuid4().hex[:12]}"})


@pytest.fixture(scope="module")
def member():
    return login("+12015550142", "1234")


@pytest.fixture(scope="module")
def nm():
    return login("tester@example.com", "1111")


@pytest.fixture(scope="module")
def hh(nm):
    r = requests.post(f"{API}/households", headers=nm, json={"name": "TEST_AutopayHome", "flat": "T-6", "society": "TEST Society", "locality": "TEST Locality"}, timeout=20)
    assert r.status_code == 200, r.text
    yield r.json()["id"]
    # cleanup: cancel any membership this run created, then archive the household
    for mid in STATE.get("membership_ids", []):
        DB.memberships.update_one({"id": mid}, {"$set": {"status": "cancelled"}})
    requests.delete(f"{API}/households/{r.json()['id']}", headers=nm, timeout=20)


class TestRazorpayAutopay:
    # ---- one-time booking order
    def test_booking_returns_real_order(self, nm, hh):
        av = requests.get(f"{API}/catalog/availability/{SVC}", timeout=20).json()
        days = av.get("days", av) if isinstance(av, dict) else av
        slot = next(((d["date"], s.get("time") or s.get("slot")) for d in days for s in d.get("slots", []) if s.get("available", True)), None)
        if not slot:
            pytest.skip("no slot")
        r = requests.post(f"{API}/bookings", headers=nm, json={"service_id": SVC, "household_id": hh, "units": 1, "date": slot[0], "slot": slot[1],
                                                                "idempotency_key": uuid.uuid4().hex}, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        STATE["booking_id"] = d["booking"]["id"]
        try:
            assert d["booking"]["status"] == "pending_payment"
            p = d["payment"]
            assert p["order_id"].startswith("order_"), p
            assert p["key_id"].startswith("rzp_test_")
            assert p["amount"] == int(round(d["booking"]["total"] * 100))
            STATE["order_id"] = p["order_id"]
        finally:
            requests.post(f"{API}/bookings/{d['booking']['id']}/cancel", headers=nm, json={"reason": "TEST cleanup"}, timeout=20)

    def test_payment_verify_bad_signature_400(self, nm):
        if "order_id" not in STATE:
            pytest.skip("no order")
        r = requests.post(f"{API}/payments/verify", headers=nm, json={"razorpay_order_id": STATE["order_id"], "razorpay_payment_id": "pay_TESTbad123",
                                                                      "razorpay_signature": "0" * 64}, timeout=20)
        assert r.status_code == 400, r.text

    # ---- membership purchase
    def test_upfront_returns_order(self, nm, hh):
        r = requests.post(f"{API}/memberships/purchase", headers=nm, json={"config": cfg(3, "upfront"), "household_id": hh, "idempotency_key": uuid.uuid4().hex}, timeout=30)
        assert r.status_code == 200, r.text
        p = r.json()["payment"]
        assert p.get("order_id", "").startswith("order_") and "subscription_id" not in p, p
        assert r.json()["summary"]["billing"] == "upfront"

    def test_monthly_returns_subscription_idempotent(self, nm, hh):
        key = uuid.uuid4().hex
        body = {"config": cfg(1, "monthly"), "household_id": hh, "idempotency_key": key}
        r1 = requests.post(f"{API}/memberships/purchase", headers=nm, json=body, timeout=30)
        assert r1.status_code == 200, r1.text
        p = r1.json()["payment"]
        assert p["subscription_id"].startswith("sub_") and "order_id" not in p, p
        assert p["amount"] == int(round(r1.json()["summary"]["due_today"] * 100))
        r2 = requests.post(f"{API}/memberships/purchase", headers=nm, json=body, timeout=30)
        assert r2.status_code == 200 and r2.json()["payment"]["subscription_id"] == p["subscription_id"]
        STATE["sub_id"] = p["subscription_id"]
        STATE["visits_per_period"] = sum(e["visits_total"] for e in r1.json()["summary"]["entitlements"])

    def test_autopay_verify_bad_sig_and_foreign_sub(self, nm, member):
        sid = STATE["sub_id"]
        bad = {"razorpay_subscription_id": sid, "razorpay_payment_id": "pay_TESTbad123", "razorpay_signature": "0" * 64}
        assert requests.post(f"{API}/memberships/autopay/verify", headers=nm, json=bad, timeout=20).status_code == 400
        assert requests.post(f"{API}/memberships/autopay/verify", headers=member, json=bad, timeout=20).status_code == 404

    # ---- webhooks
    def test_webhook_invalid_signature_400(self):
        r = hook("subscription.charged", STATE["sub_id"], "pay_TEST_x", secret="wrong-secret")
        assert r.status_code == 400

    def test_webhook_charge_activates(self, nm):
        STATE["pay1"] = f"pay_TEST{uuid.uuid4().hex[:10]}"
        r = hook("subscription.charged", STATE["sub_id"], STATE["pay1"])
        assert r.status_code == 200, r.text
        m = requests.get(f"{API}/membership", headers=nm, timeout=20).json()["membership"]
        assert m and m["status"] == "active"
        STATE.setdefault("membership_ids", []).append(m["id"])
        assert m["autopay"]["status"] == "active" and m["autopay"]["subscription_id"] == STATE["sub_id"]
        STATE["end1"], STATE["visits1"] = m["end_date"], m["visits_total"]

    def test_webhook_duplicate_payment_no_double_extend(self, nm):
        r = hook("subscription.charged", STATE["sub_id"], STATE["pay1"])  # new event id, same payment id
        assert r.status_code == 200
        m = requests.get(f"{API}/membership", headers=nm, timeout=20).json()["membership"]
        assert m["end_date"] == STATE["end1"] and m["visits_total"] == STATE["visits1"]

    def test_webhook_second_payment_renews(self, nm):
        r = hook("subscription.charged", STATE["sub_id"], f"pay_TEST{uuid.uuid4().hex[:10]}", extra={"paid_count": 2})
        assert r.status_code == 200
        m = requests.get(f"{API}/membership", headers=nm, timeout=20).json()["membership"]
        assert m["end_date"] == (date.fromisoformat(STATE["end1"]) + timedelta(days=30)).isoformat()
        assert m["visits_total"] == STATE["visits1"] + STATE["visits_per_period"]
        assert m["autopay"]["status"] == "active"

    def test_webhook_halted(self, nm):
        r = hook("subscription.halted", STATE["sub_id"], extra={"paid_count": 2})
        assert r.status_code == 200
        m = requests.get(f"{API}/membership", headers=nm, timeout=20).json()["membership"]
        assert m["autopay"]["status"] == "halted"
        notes = requests.get(f"{API}/notifications", headers=nm, timeout=20).json()
        assert any(n.get("title") == "Autopay payment failed" for n in notes)

    def test_cancel_autopay(self, nm):
        r = requests.post(f"{API}/memberships/autopay/cancel", headers=nm, timeout=30)
        assert r.status_code == 200, r.text
        m = requests.get(f"{API}/membership", headers=nm, timeout=20).json()["membership"]
        assert m["autopay"]["status"] == "cancelled" and m["status"] == "active"
        assert requests.post(f"{API}/memberships/autopay/cancel", headers=nm, timeout=20).status_code == 404

    def test_member_membership_untouched(self, member):
        m = requests.get(f"{API}/membership", headers=member, timeout=20).json()["membership"]
        assert m and m["status"] == "active" and not (m.get("autopay") or {}).get("subscription_id") == STATE.get("sub_id")
