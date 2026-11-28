# Helper (not a test): race check — concurrent POST /bookings/{id}/review on one completed TEST booking (no unique index on reviews.booking_id)
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

sys.path.insert(0, "/app/backend")
from tests.test_iter6_razorpay_autopay import API, DB  # noqa: E402

tok = requests.post(f"{API}/auth/login", json={"identifier": "tester@example.com", "pin": "1111"}, timeout=20).json()["token"]
H = {"Authorization": f"Bearer {tok}"}
uid = DB.users.find_one({"email": "tester@example.com"})["id"]
bid = f"TEST_{uuid.uuid4().hex[:10]}"
DB.bookings.insert_one({"id": bid, "user_id": uid, "status": "completed", "service_id": "TEST_svc", "service_name": "TEST", "created_at": "2026-11-01T00:00:00+00:00"})
try:
    with ThreadPoolExecutor(8) as ex:
        codes = list(ex.map(lambda _: requests.post(f"{API}/bookings/{bid}/review", headers=H, json={"rating": 5}, timeout=20).status_code, range(8)))
    print("codes", codes, "reviews stored:", DB.reviews.count_documents({"booking_id": bid}))
finally:
    print("cleanup", DB.reviews.delete_many({"booking_id": bid}).deleted_count, DB.bookings.delete_one({"id": bid}).deleted_count)
