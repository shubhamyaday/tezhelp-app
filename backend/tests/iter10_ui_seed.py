# Helper (not a test): `python tests/iter10_ui_seed.py seed|cleanup` — iter9 UI seed + APPROVED TEST review on Bathroom Care + confirmed TEST booking dated today (banner check)
import json
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone

import requests

sys.path.insert(0, "/app/backend")
from tests.test_iter6_razorpay_autopay import API, DB  # noqa: E402

F = "/tmp/iter10_ui.json"
if sys.argv[1] == "seed":
    print(subprocess.run([sys.executable, "tests/iter9_ui_seed.py", "seed"], capture_output=True, text=True, cwd="/app/backend").stdout)
    s = json.load(open("/tmp/iter9_ui.json"))
    H = {"Authorization": f"Bearer {requests.post(f'{API}/auth/login', json={'identifier': 'tester@example.com', 'pin': '1111'}, timeout=20).json()['token']}"}
    A = {"Authorization": f"Bearer {requests.post(f'{API}/auth/login', json={'identifier': '9028489568', 'pin': '3070'}, timeout=20).json()['token']}"}
    r = requests.post(f"{API}/bookings/{s['bid']}/review", headers=H, json={"rating": 5, "comment": "TEST_Spotless bathroom, very polite"}, timeout=20).json()
    print("approve", requests.put(f"{API}/admin/reviews/{r['id']}", headers=A, json={"status": "approved"}, timeout=20).status_code)
    b = DB.bookings.find_one({"id": s["bid"]}, {"_id": 0})
    cid = f"TEST_{uuid.uuid4().hex[:10]}"
    today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date().isoformat()
    b2 = {**b, "id": cid, "code": "TH-TEST10", "status": "confirmed", "date": today, "idempotency_key": f"TEST_{uuid.uuid4().hex}"}
    DB.bookings.insert_one(b2)
    json.dump({"cid": cid, "rid": r["id"]}, open(F, "w"))
    print("seeded confirmed", cid, "review", r["id"])
else:
    s = json.load(open(F))
    print("confirmed booking", DB.bookings.delete_one({"id": s["cid"]}).deleted_count)
    print(subprocess.run([sys.executable, "tests/iter9_ui_seed.py", "cleanup"], capture_output=True, text=True, cwd="/app/backend").stdout)
