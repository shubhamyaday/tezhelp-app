# Helper (not a test): `python tests/iter7_member_helper.py activate|cleanup` — simple-plan membership for tester@example.com via signed webhook
import json
import sys
import uuid

import requests

sys.path.insert(0, "/app/backend")
from tests.test_iter6_razorpay_autopay import API, DB, hook  # noqa: E402

r = requests.post(f"{API}/auth/login", json={"identifier": "tester@example.com", "pin": "1111"}, timeout=20)
H = {"Authorization": f"Bearer {r.json()['token']}"}
if sys.argv[1] == "activate":
    plan = requests.get(f"{API}/catalog/plans", timeout=20).json()[0]["id"]
    p = requests.post(f"{API}/memberships/purchase", headers=H, json={"plan_id": plan, "household_id": None, "idempotency_key": f"TEST_{uuid.uuid4().hex}"}, timeout=40).json()
    sub = p["payment"]["subscription_id"]
    print("hook", hook("subscription.charged", sub, payment_id=f"pay_TEST{uuid.uuid4().hex[:10]}").status_code)
    m = requests.get(f"{API}/membership", headers=H, timeout=20).json()["membership"]
    json.dump({"mid": m["id"]}, open("/tmp/iter7_member.json", "w"))
    print("active", m["id"], m["status"], m["autopay"]["status"])
else:
    print("cancel autopay", requests.post(f"{API}/memberships/autopay/cancel", headers=H, timeout=40).status_code)
    mid = json.load(open("/tmp/iter7_member.json"))["mid"]
    print("cancelled", DB.memberships.update_one({"id": mid}, {"$set": {"status": "cancelled"}}).modified_count)
    print("now", requests.get(f"{API}/membership", headers=H, timeout=20).json()["membership"])
