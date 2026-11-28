# Helper (not a test): `python tests/iter9_ui_seed.py seed|cleanup` — completed TEST booking + PAID TEST order for tester@example.com (UI review/payments test)
import json
import sys
import uuid
from datetime import datetime, timezone

import requests

sys.path.insert(0, "/app/backend")
from tests.test_iter6_razorpay_autopay import API, DB  # noqa: E402

BATH = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"
F = "/tmp/iter9_ui.json"
if sys.argv[1] == "seed":
    H = {"Authorization": f"Bearer {requests.post(f'{API}/auth/login', json={'identifier': 'tester@example.com', 'pin': '1111'}, timeout=20).json()['token']}"}
    hh = requests.post(f"{API}/households", headers=H, json={"name": "TEST_Iter9UI", "flat": "T-9", "society": "TEST Soc", "locality": "Telibagh",
                                                            "city": "Lucknow", "pincode": "226002"}, timeout=20).json()
    av = requests.get(f"{API}/catalog/availability/{BATH}", timeout=20).json()
    days = av.get("days", av) if isinstance(av, dict) else av
    slot = next(((d["date"], s.get("time") or s.get("slot")) for d in days for s in d.get("slots", []) if s.get("available", True)))
    b = requests.post(f"{API}/bookings", headers=H, json={"service_id": BATH, "household_id": hh["id"], "units": 1, "date": slot[0], "slot": slot[1],
                                                         "idempotency_key": f"TEST_{uuid.uuid4().hex}"}, timeout=30).json()["booking"]
    DB.bookings.update_one({"id": b["id"]}, {"$set": {"status": "completed", "payment_status": "paid", "amount_paid": b["total"]}})
    oid = f"TEST_{uuid.uuid4().hex[:10]}"
    now = datetime.now(timezone.utc).isoformat()
    DB.orders.insert_one({"id": oid, "user_id": b["user_id"], "kind": "booking", "ref_id": b["id"], "status": "PAID", "amount": b["total"],
                          "description": "TEST Bathroom Care booking", "created_at": now, "paid_at": now, "razorpay_payment_id": "pay_TESTiter9ui"})
    json.dump({"hh": hh["id"], "bid": b["id"], "oid": oid}, open(F, "w"))
    print("seeded", b["id"], b["code"], oid)
else:
    s = json.load(open(F))
    H = {"Authorization": f"Bearer {requests.post(f'{API}/auth/login', json={'identifier': 'tester@example.com', 'pin': '1111'}, timeout=20).json()['token']}"}
    print("reviews", DB.reviews.delete_many({"booking_id": s["bid"]}).deleted_count, "booking", DB.bookings.delete_one({"id": s["bid"]}).deleted_count,
          "order", DB.orders.delete_one({"id": s["oid"]}).deleted_count, "invoice", DB.invoices.delete_one({"payment_id": f"o_{s['oid']}"}).deleted_count,
          "hh", requests.delete(f"{API}/households/{s['hh']}", headers=H, timeout=20).status_code)
