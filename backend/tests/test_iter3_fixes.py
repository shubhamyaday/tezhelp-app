# Tez iteration 3 fixes: has_pin on /me + create PIN, per-client lockout, invite restricted to customers, file sizes
import os, uuid, random, subprocess
import pytest, requests
from dotenv import dotenv_values
from pymongo import MongoClient

BASE_URL = (os.environ.get("EXPO_BACKEND_URL") or dotenv_values("/app/frontend/.env")["EXPO_PUBLIC_BACKEND_URL"]).rstrip("/")
API = BASE_URL + "/api"
LOCAL = "http://localhost:8001/api"  # only used to simulate distinct client IPs (ingress appends real IP to XFF)
_env = dotenv_values("/app/backend/.env")
mdb = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]
ACCOUNTS = [("9028489568", "3070", "admin"), ("+12015550142", "1234", "customer"), ("tester@example.com", "1111", "customer")]
CREATED = []


def h(t):
    return {"Authorization": f"Bearer {t}"}


def login(ident, pin, base=API, xff=None):
    hd = {"X-Forwarded-For": xff} if xff else {}
    return requests.post(f"{base}/auth/login", json={"identifier": ident, "pin": pin}, headers=hd, timeout=20)


def new_user(pin="4321"):
    mobile = "9" + "".join(random.choice("0123456789") for _ in range(9))
    r = requests.post(f"{API}/auth/register", json={"name": "TEST_Iter3", "mobile": mobile,
                      "email": f"test_{uuid.uuid4().hex[:6]}@example.com", "pin": pin, "confirm_pin": pin}, timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()
    CREATED.append(d["user"]["id"])
    return {"mobile": mobile, "id": d["user"]["id"], "token": d["token"], "pin": pin}


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for i in CREATED:
        mdb.users.delete_one({"id": i})
        mdb.notifications.delete_many({"user_id": i})
        mdb.audit_logs.delete_many({"entity_id": i})


@pytest.fixture(scope="module")
def admin():
    r = login("9028489568", "3070")
    assert r.status_code == 200, r.text
    return r.json()


# FIX 2: has_pin on /me for seeded accounts
@pytest.mark.parametrize("ident,pin,role", ACCOUNTS)
def test_me_has_pin_true(ident, pin, role):
    r = login(ident, pin)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["has_pin"] is True
    me = requests.get(f"{API}/me", headers=h(r.json()["token"]), timeout=20).json()
    assert me["user"]["has_pin"] is True and me["user"]["role"] == role
    assert "pin_hash" not in me["user"]


# FIX 2: user without PIN -> has_pin false, can create PIN without current PIN
SHARED = {}


def test_create_pin_without_current():
    u = SHARED["u"] = new_user()
    mdb.users.update_one({"id": u["id"]}, {"$unset": {"pin_hash": ""}})
    me = requests.get(f"{API}/me", headers=h(u["token"]), timeout=20).json()
    assert me["user"]["has_pin"] is False
    r = requests.post(f"{API}/auth/change-pin", headers=h(u["token"]), json={"pin": "5678", "confirm_pin": "5678"}, timeout=20)
    assert r.status_code == 200, r.text
    me = requests.get(f"{API}/me", headers=h(u["token"]), timeout=20).json()
    assert me["user"]["has_pin"] is True
    assert login(u["mobile"], "5678").status_code == 200
    # now that a PIN exists, current PIN is required
    r = requests.post(f"{API}/auth/change-pin", headers=h(u["token"]), json={"pin": "1111", "confirm_pin": "1111"}, timeout=20)
    assert r.status_code == 400


# FIX 3: lockout per account + client IP
def test_lockout_per_client():
    u = new_user()
    a, b = f"10.77.{random.randint(1,250)}.1", f"10.78.{random.randint(1,250)}.2"
    codes = [login(u["mobile"], "0000", LOCAL, a).status_code for _ in range(5)]
    assert codes == [401] * 5, codes
    r = login(u["mobile"], u["pin"], LOCAL, a)
    assert r.status_code == 429, r.text
    r = login(u["mobile"], u["pin"], LOCAL, b)
    assert r.status_code == 200, r.text


# FIX 3 (gap check): per-account global bucket of 10 attempts/15min regardless of IP
def test_other_clients_cannot_block_owner():
    u = new_user()
    for n in range(2):
        for _ in range(5):
            login(u["mobile"], "0000", LOCAL, f"10.90.{random.randint(1,250)}.{n+1}")
    r = login(u["mobile"], u["pin"], LOCAL, f"10.91.{random.randint(1,250)}.9")
    assert r.status_code == 200, f"owner blocked after 10 wrong attempts from 2 other IPs: {r.status_code} {r.text}"


# FIX 4: invite restricted to customers
def test_invite_admin_404(admin):
    r = requests.post(f"{API}/admin/customers/{admin['user']['id']}/invite", headers=h(admin["token"]), timeout=20)
    assert r.status_code == 404, r.text


def test_invite_customer_ok(admin):
    u = SHARED.get("u") or new_user()
    r = requests.post(f"{API}/admin/customers/{u['id']}/invite", headers=h(admin["token"]), timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()
    assert len(d["code"]) == 6 and "Forgot PIN" in d["message"] and d["whatsapp_url"].startswith("https://wa.me/")
    s = requests.post(f"{API}/auth/set-pin", json={"identifier": u["mobile"], "code": d["code"], "pin": "2468", "confirm_pin": "2468"}, timeout=20)
    assert s.status_code == 200, s.text
    r = login(u["mobile"], "2468")
    assert r.status_code == 200
    u["token"] = r.json()["token"]  # set-pin revokes older sessions


def test_invite_needs_admin():
    u = SHARED.get("u") or new_user()
    r = requests.post(f"{API}/admin/customers/{u['id']}/invite", headers=h(u["token"]), timeout=20)
    assert r.status_code in (401, 403)


# FIX 7/8: server.py size, old test removed
def test_file_hygiene():
    n = int(subprocess.check_output(["wc", "-l", "/app/backend/server.py"]).split()[0])
    assert n < 700
    assert not os.path.exists("/app/backend/tests/test_tez_api.py")


def test_google_invalid_session():
    r = requests.post(f"{API}/auth/google", json={"session_id": "invalid123"}, timeout=30)
    assert r.status_code == 401
