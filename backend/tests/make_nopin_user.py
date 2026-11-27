# Helper: creates a TEST_ customer (PIN 4321) and prints id/mobile; `unset <id>` removes pin_hash; `del <id>` deletes it
import sys, random, uuid, requests
from dotenv import dotenv_values
from pymongo import MongoClient

API = dotenv_values("/app/frontend/.env")["EXPO_PUBLIC_BACKEND_URL"].rstrip("/") + "/api"
_env = dotenv_values("/app/backend/.env")
mdb = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]
if len(sys.argv) > 2 and sys.argv[1] == "unset":
    print(mdb.users.update_one({"id": sys.argv[2]}, {"$unset": {"pin_hash": ""}}).modified_count)
elif len(sys.argv) > 2 and sys.argv[1] == "del":
    for i in sys.argv[2:]:
        mdb.users.delete_one({"id": i}); mdb.notifications.delete_many({"user_id": i}); mdb.audit_logs.delete_many({"entity_id": i})
    print("deleted")
else:
    mobile = "9" + "".join(random.choice("0123456789") for _ in range(9))
    r = requests.post(f"{API}/auth/register", json={"name": "TEST_NoPin", "mobile": mobile, "email": f"test_{uuid.uuid4().hex[:6]}@example.com",
                                                   "pin": "4321", "confirm_pin": "4321"}, timeout=20)
    print(r.status_code, r.json().get("user", {}).get("id"), mobile, r.text[:80] if r.status_code != 200 else "")
