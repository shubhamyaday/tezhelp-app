# Module-level tests (single xdist scope -> run in file order on one worker; tests share state)
# Tez: PIN auth (mobile/email), register (no OTP), activation/reset codes, change-pin, logout, Google, session, regressions
import os, uuid, random, base64, json, time
from datetime import datetime, timedelta, timezone
import pytest, requests
from dotenv import dotenv_values
from pymongo import MongoClient

BASE_URL = (os.environ.get("EXPO_BACKEND_URL") or dotenv_values("/app/frontend/.env")["EXPO_PUBLIC_BACKEND_URL"]).rstrip("/")
API = BASE_URL + "/api"
_env = dotenv_values("/app/backend/.env")
mdb = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]

ADMIN = ("9028489568", "3070")
MEMBER = ("+12015550142", "1234")
EMAIL_USER = ("tester@example.com", "1111")
CREATED_USER_IDS = []
CREATED_BOOKING_IDS = []


def login(identifier, pin, xff=None):
    # xff: simulate a distinct client by calling the backend directly (ingress appends the real IP to XFF)
    base, hd = ("http://localhost:8001/api", {"X-Forwarded-For": xff}) if xff else (API, {})
    return requests.post(f"{base}/auth/login", json={"identifier": identifier, "pin": pin}, headers=hd, timeout=20)


def h(tok):
    return {"Authorization": f"Bearer {tok}"}


def rand_mobile():
    return "9" + "".join(random.choice("0123456789") for _ in range(9))


@pytest.fixture(scope="module")
def admin_tok():
    r = login(*ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["role"] == "admin"
    return r.json()["token"]


@pytest.fixture(scope="module")
def member_tok():
    r = login(*MEMBER)
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for i in CREATED_USER_IDS:
        mdb.users.delete_one({"id": i})
        mdb.notifications.delete_many({"user_id": i})
    for b in CREATED_BOOKING_IDS:
        mdb.bookings.delete_one({"id": b})


@pytest.fixture(scope="module")
def test_user():
    mobile, email = rand_mobile(), f"TEST_{uuid.uuid4().hex[:6]}@Example.com"
    r = requests.post(f"{API}/auth/register", json={"name": "TEST_User", "mobile": mobile, "email": email,
                                                     "pin": "4321", "confirm_pin": "4321"}, timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()
    CREATED_USER_IDS.append(d["user"]["id"])
    assert d["user"]["email"] == email.lower() and d["user"]["mobile"] == "+91" + mobile
    return {"mobile": mobile, "email": email, "token": d["token"], "id": d["user"]["id"], "pin": "4321"}


# --- TestLogin
def test_admin_mobile_login(admin_tok):
    me = requests.get(f"{API}/me", headers=h(admin_tok), timeout=20)
    assert me.status_code == 200

def test_email_login():
    r = login(*EMAIL_USER)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == "tester@example.com"
    # uppercase email works
    r2 = login("TESTER@example.com", "1111")
    assert r2.status_code == 200, r2.text

def test_token_long_lived(admin_tok):
    payload = json.loads(base64.urlsafe_b64decode(admin_tok.split(".")[1] + "=="))
    assert payload["exp"] - time.time() > 9 * 365 * 86400

def test_no_token_401():
    assert requests.get(f"{API}/me", timeout=20).status_code == 401


# --- TestRegister
def test_register_and_me(test_user):
    me = requests.get(f"{API}/me", headers=h(test_user["token"]), timeout=20)
    assert me.status_code == 200, me.text

def test_duplicates_and_validation(test_user):
    base = {"name": "TEST_Dup", "pin": "1111", "confirm_pin": "1111"}
    r = requests.post(f"{API}/auth/register", json={**base, "mobile": test_user["mobile"]}, timeout=20)
    assert r.status_code == 409 and "ACCOUNT_EXISTS" in r.text
    r = requests.post(f"{API}/auth/register", json={**base, "mobile": rand_mobile(), "email": test_user["email"].upper()}, timeout=20)
    assert r.status_code == 409 and "ACCOUNT_EXISTS" in r.text
    r = requests.post(f"{API}/auth/register", json={**base, "mobile": rand_mobile(), "confirm_pin": "2222"}, timeout=20)
    assert r.status_code == 400
    r = requests.post(f"{API}/auth/register", json={**base, "mobile": rand_mobile(), "pin": "12", "confirm_pin": "12"}, timeout=20)
    assert r.status_code in (400, 422)


# --- TestChangePinAndLockout
def test_change_pin(test_user):
    r = requests.post(f"{API}/auth/change-pin", headers=h(test_user["token"]), json={"current_pin": "0000", "pin": "5678", "confirm_pin": "5678"}, timeout=20)
    assert r.status_code == 400
    r = requests.post(f"{API}/auth/change-pin", headers=h(test_user["token"]), json={"current_pin": "4321", "pin": "5678", "confirm_pin": "5678"}, timeout=20)
    assert r.status_code == 200, r.text
    assert login(test_user["email"], "5678").status_code == 200
    test_user["pin"] = "5678"

def test_wrong_pin_lockout(test_user):
    ip = f"10.66.{random.randint(1, 250)}.{random.randint(1, 250)}"  # lockout is per account + client IP
    codes = [login(test_user["mobile"], "0000", ip).status_code for _ in range(5)]
    assert codes == [401] * 5, codes
    r = login(test_user["mobile"], test_user["pin"], ip)
    assert r.status_code == 429, r.text  # locked even with correct PIN for that client


# --- TestActivationReset
def test_activation_flow(admin_tok):
    mobile = rand_mobile()
    r = requests.post(f"{API}/admin/customers", headers=h(admin_tok), json={"name": "TEST_Pending", "mobile": mobile}, timeout=20)
    assert r.status_code in (200, 201), r.text
    cid = r.json()["id"]
    CREATED_USER_IDS.append(cid)
    r = login(mobile, "1111")
    assert r.status_code == 403 and "ACTIVATION_REQUIRED" in r.text
    inv = requests.post(f"{API}/admin/customers/{cid}/invite", headers=h(admin_tok), timeout=20)
    assert inv.status_code == 200, inv.text
    code = inv.json()["code"]
    assert len(code) == 6 and code.isdigit() and inv.json()["whatsapp_url"].startswith("https://wa.me/")
    bad = "000000" if code != "000000" else "111111"
    r = requests.post(f"{API}/auth/set-pin", json={"identifier": mobile, "code": bad, "pin": "2468", "confirm_pin": "2468"}, timeout=20)
    assert r.status_code == 400
    r = requests.post(f"{API}/auth/set-pin", json={"identifier": mobile, "code": code, "pin": "2468", "confirm_pin": "2468"}, timeout=20)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["status"] == "active"
    assert login(mobile, "2468").status_code == 200

def test_reset_revokes_old_sessions_and_attempt_limit(admin_tok, test_user):
    old = login(test_user["mobile"], test_user["pin"])
    assert old.status_code == 200, old.text
    old_tok = old.json()["token"]
    code = requests.post(f"{API}/admin/customers/{test_user['id']}/invite", headers=h(admin_tok), timeout=20).json()["code"]
    r = requests.post(f"{API}/auth/set-pin", json={"identifier": test_user["email"], "code": code, "pin": "1357", "confirm_pin": "1357"}, timeout=20)
    assert r.status_code == 200, r.text
    assert requests.get(f"{API}/me", headers=h(old_tok), timeout=20).status_code == 401
    assert requests.get(f"{API}/me", headers=h(r.json()["token"]), timeout=20).status_code == 200
    test_user["pin"], test_user["token"] = "1357", r.json()["token"]
    # 5 wrong codes invalidate the code
    code = requests.post(f"{API}/admin/customers/{test_user['id']}/invite", headers=h(admin_tok), timeout=20).json()["code"]
    bad = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert requests.post(f"{API}/auth/set-pin", json={"identifier": test_user["mobile"], "code": bad, "pin": "1357", "confirm_pin": "1357"}, timeout=20).status_code == 400
    r = requests.post(f"{API}/auth/set-pin", json={"identifier": test_user["mobile"], "code": code, "pin": "1357", "confirm_pin": "1357"}, timeout=20)
    assert r.status_code == 400, r.text


# --- TestGoogleLogoutExpiry
def test_google_invalid():
    r = requests.post(f"{API}/auth/google", json={"session_id": "invalid-session-xyz"}, timeout=30)
    assert r.status_code == 401, r.text

def test_stale_pending_booking_expires(test_user):
    bid = "TEST_" + uuid.uuid4().hex
    old = (datetime.now(timezone.utc) - timedelta(minutes=60)).isoformat()
    mdb.bookings.insert_one({"id": bid, "user_id": test_user["id"], "status": "pending_payment", "payment_status": "pending",
                             "date": "2099-01-01", "slot": "10:00", "created_at": old, "total": 1})
    CREATED_BOOKING_IDS.append(bid)
    r = requests.get(f"{API}/bookings", headers=h(test_user["token"]), timeout=20)
    assert r.status_code == 200, r.text
    assert mdb.bookings.find_one({"id": bid})["status"] == "expired"

def test_logout_revokes(test_user):
    r = requests.post(f"{API}/auth/logout", headers=h(test_user["token"]), timeout=20)
    assert r.status_code == 200
    assert requests.get(f"{API}/me", headers=h(test_user["token"]), timeout=20).status_code == 401


# --- TestTezAndCsv
def test_member_data(member_tok):
    assert requests.get(f"{API}/membership", headers=h(member_tok), timeout=20).status_code == 200
    assert requests.get(f"{API}/bookings", headers=h(member_tok), timeout=20).status_code == 200

def test_tez_context_message(member_tok):
    r = requests.get(f"{API}/tez/context", headers=h(member_tok), timeout=20)
    assert r.status_code == 200, r.text
    assert "messages" in r.json() and r.json()["topics"]
    topic = r.json()["topics"][0]["id"]
    m = requests.post(f"{API}/tez/message", headers=h(member_tok), json={"topic": topic}, timeout=60)
    assert m.status_code == 200, m.text

def test_csv_endpoints(admin_tok):
    s = requests.get(f"{API}/admin/csv/sample", headers=h(admin_tok), timeout=20)
    assert s.status_code == 200 and "name,mobile" in s.text
    mobile = rand_mobile()
    csv_text = f"name,mobile,email\nTEST_Csv User,{mobile},\n"
    p = requests.post(f"{API}/admin/csv/preview", headers=h(admin_tok), json={"csv_text": csv_text}, timeout=30)
    assert p.status_code == 200, p.text
    i = requests.post(f"{API}/admin/csv/import", headers=h(admin_tok), json={"csv_text": csv_text}, timeout=30)
    assert i.status_code == 200, i.text
    u = mdb.users.find_one({"mobile": "+91" + mobile})
    assert u is not None and u["status"] == "pending_activation"
    CREATED_USER_IDS.append(u["id"])
    mdb.households.delete_many({"user_id": u["id"]})
