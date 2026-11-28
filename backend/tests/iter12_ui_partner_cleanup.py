# Iteration 12: verify + deactivate the partner created from the admin UI (by id), check edit-screen data
import sys

import requests

from tests.test_iter6_razorpay_autopay import API, DB

PID = sys.argv[1]
a = {"Authorization": "Bearer " + requests.post(f"{API}/auth/login", json={"identifier": "9028489568", "pin": "3070"}).json()["token"]}
r = requests.post(f"{API}/auth/login", json={"identifier": "9000077711", "pin": "9753"})
print("ui partner login", r.status_code, r.json().get("user", {}).get("role"))
g = requests.get(f"{API}/admin/partners/{PID}", headers=a).json()
print("weekly", {k: (v["on"], v["start"], v["end"]) for k, v in g["weekly"].items()}, g["leave_dates"], g["photo_url"])
body = {k: g[k] for k in ("name", "mobile", "photo_url", "categories", "weekly", "leave_dates")} | {"active": False, "pin": None}
print("deactivate", requests.put(f"{API}/admin/partners/{PID}", json=body, headers=a).json()["status"])
