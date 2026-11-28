# Iteration 13 UI seed/cleanup: `seed` books two member visits assigned to Ravi (one moved to today, one 3 days ahead);
# `cleanup <bid> <bid>` deletes those TEST bookings (by id) and their notifications, and restores Ravi online.
import sys
import uuid
from datetime import datetime, timedelta, timezone

import requests

from tests.test_iter6_razorpay_autopay import API, DB

IST = timezone(timedelta(hours=5, minutes=30))
BATH = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"
RAVI = "201e3d8a-92ea-4fe0-9b8a-7716a82e9824"
HH = "3109334e-6780-441f-9c23-97b0388271a2"


def tok(i, p):
    return {"Authorization": "Bearer " + requests.post(f"{API}/auth/login", json={"identifier": i, "pin": p}).json()["token"]}


if sys.argv[1] == "seed":
    m, a = tok("+12015550142", "1234"), tok("9028489568", "3070")
    today = datetime.now(IST).date()
    out = []
    for days, slot, move_today in ((1, "18:00", True), (3, "12:00", False)):
        r = requests.post(f"{API}/bookings", json={"service_id": BATH, "household_id": HH, "date": (today + timedelta(days=days)).isoformat(),
                                                   "slot": slot, "idempotency_key": "TEST_" + uuid.uuid4().hex, "notes": "TEST_ iter13 UI"}, headers=m)
        b = r.json()["booking"]
        if b["status"] == "pending_payment":
            DB.bookings.update_one({"id": b["id"]}, {"$set": {"status": "confirmed"}})
        if not b.get("assigned_to") or b["assigned_to"] != RAVI:
            requests.patch(f"{API}/admin/bookings/{b['id']}", json={"assigned_to": RAVI}, headers=a)
        if move_today:
            DB.bookings.update_one({"id": b["id"]}, {"$set": {"date": today.isoformat()}})
        out.append(b["id"])
    print(" ".join(out))
else:
    for bid in sys.argv[2:]:
        DB.bookings.delete_one({"id": bid, "notes": "TEST_ iter13 UI"})
        DB.notifications.delete_many({"link": f"/bookings/{bid}"})
    DB.users.update_one({"id": RAVI}, {"$set": {"partner.online": True}})
    print("cleaned")
