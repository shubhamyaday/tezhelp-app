# Iteration 12 UI seed/cleanup: `python tests/iter12_ui_seed.py seed` books a free member visit (auto-assigns Ravi) and moves it to today;
# `python tests/iter12_ui_seed.py cleanup <bid>` cancels it via admin and restores Ravi online.
import sys
import uuid
from datetime import datetime, timedelta, timezone

import requests

from tests.test_iter6_razorpay_autopay import API, DB

IST = timezone(timedelta(hours=5, minutes=30))
BATH = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"
RAVI = "201e3d8a-92ea-4fe0-9b8a-7716a82e9824"


def tok(i, p):
    return {"Authorization": "Bearer " + requests.post(f"{API}/auth/login", json={"identifier": i, "pin": p}).json()["token"]}


if sys.argv[1] == "seed":
    m = tok("+12015550142", "1234")
    tomorrow = (datetime.now(IST).date() + timedelta(days=1)).isoformat()
    av = requests.get(f"{API}/catalog/availability/{BATH}").json()
    slot = next(d for d in av if d["date"] == tomorrow)["slots"][-1]["time"]
    r = requests.post(f"{API}/bookings", json={"service_id": BATH, "household_id": "3109334e-6780-441f-9c23-97b0388271a2", "date": tomorrow,
                                               "slot": slot, "idempotency_key": "TEST_" + uuid.uuid4().hex, "notes": "TEST_ UI partner job"}, headers=m)
    b = r.json()["booking"]
    DB.bookings.update_one({"id": b["id"]}, {"$set": {"date": datetime.now(IST).date().isoformat()}})
    print(b["id"], b["status"], b["total"], DB.bookings.find_one({"id": b["id"]}, {"_id": 0, "assigned_name": 1, "date": 1, "slot": 1}))
else:
    a = tok("9028489568", "3070")
    print(requests.patch(f"{API}/admin/bookings/{sys.argv[2]}", json={"status": "cancelled"}, headers=a).status_code)
    DB.users.update_one({"id": RAVI}, {"$set": {"partner.online": True}})
