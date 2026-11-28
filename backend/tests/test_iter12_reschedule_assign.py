# Iteration 12: reschedule keeps the old partner even when that partner can't work the new time (assignment not re-evaluated)
import random
import uuid
from datetime import datetime, timedelta, timezone

import requests

from tests.test_iter6_razorpay_autopay import API, DB, login

BATH = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"
IST = timezone(timedelta(hours=5, minutes=30))
D1 = (datetime.now(IST).date() + timedelta(days=1)).isoformat()
D2 = (datetime.now(IST).date() + timedelta(days=2)).isoformat()
WEEK = {str(d): {"on": True, "start": "08:00", "end": "20:00"} for d in range(7)}


def test_reschedule_reassigns_when_partner_unavailable():
    a, m = login("9028489568", "3070"), login("+12015550142", "1234")
    mob = f"90000{random.randint(10000, 99999)}"
    pb = {"name": "TEST_Partner Resched", "mobile": mob, "pin": "1357", "photo_url": "", "categories": ["Bathroom"], "weekly": WEEK,
          "leave_dates": [], "active": True}
    pid = requests.post(f"{API}/admin/partners", json=pb, headers=a).json()["id"]
    bid = None
    try:
        r = requests.post(f"{API}/bookings", json={"service_id": BATH, "household_id": "3109334e-6780-441f-9c23-97b0388271a2", "date": D1,
                                                   "slot": "10:00", "idempotency_key": "TEST_" + uuid.uuid4().hex, "notes": "TEST_ resched"}, headers=m)
        bid = r.json()["booking"]["id"]
        DB.bookings.update_one({"id": bid, "status": "pending_payment"}, {"$set": {"status": "confirmed"}})  # TEST booking: skip payment
        assert requests.patch(f"{API}/admin/bookings/{bid}", json={"assigned_to": pid}, headers=a).json()["assigned_to"] == pid
        requests.put(f"{API}/admin/partners/{pid}", json=pb | {"pin": None, "leave_dates": [D2]}, headers=a)
        rr = requests.post(f"{API}/bookings/{bid}/reschedule", json={"date": D2, "slot": "10:00"}, headers=m)
        assert rr.status_code == 200, rr.text  # Ravi is free on D2, so the slot is offered
        d = requests.get(f"{API}/bookings/{bid}", headers=m).json()
        assert d["date"] == D2
        assert d["assigned_to"] != pid, "booking moved to a day the assigned partner is on leave but stays assigned to them"
    finally:
        if bid:
            requests.patch(f"{API}/admin/bookings/{bid}", json={"status": "cancelled"}, headers=a)
        requests.put(f"{API}/admin/partners/{pid}", json=pb | {"pin": None, "active": False}, headers=a)
