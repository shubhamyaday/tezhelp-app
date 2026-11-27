# Helper: adjust member (+12015550142) visit balance via admin API. usage: python admin_visits_helper.py <delta>|show
import os, sys, json, requests
API = os.environ["EXPO_BACKEND_URL"].rstrip("/") + "/api"
TOK = "/tmp/admin_tok"
if os.path.exists(TOK):
    tok = open(TOK).read().strip()
else:
    r = requests.post(f"{API}/auth/login", json={"mobile": "9028489568", "pin": "3070"}, timeout=20)
    print("admin login", r.status_code, r.json().get("user", {}).get("role"))
    tok = r.json()["token"]; open(TOK, "w").write(tok)
H = {"Authorization": f"Bearer {tok}"}
ms = requests.get(f"{API}/admin/memberships", headers=H, timeout=20).json()
items = ms if isinstance(ms, list) else ms.get("items", ms.get("memberships", []))
m = next(x for x in items if "2015550142" in json.dumps(x) and x.get("status") == "active")
print("membership", m["id"], "visits_total", m.get("visits_total"), "used", m.get("visits_used"), "remaining", m.get("visits_remaining"))
if sys.argv[1] != "show":
    r = requests.post(f"{API}/admin/memberships/{m['id']}/action", json={"action": "adjust_visits", "visits_delta": int(sys.argv[1])}, headers=H, timeout=20)
    print("adjust", r.status_code, r.text[:200])
