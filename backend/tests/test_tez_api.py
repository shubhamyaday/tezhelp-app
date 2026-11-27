# Tez API regression suite: auth (PIN + Clerk OTP), catalog, quote/booking, membership, Tez concierge, admin, CSV, isolation
import os, uuid, time, random
import pytest, requests
from dotenv import dotenv_values
from pymongo import MongoClient

BASE_URL = os.environ.get("EXPO_BACKEND_URL") or os.environ["EXPO_PUBLIC_BACKEND_URL"]
BASE_URL = BASE_URL.rstrip("/")
API = BASE_URL + "/api"
ENV = dotenv_values("/app/backend/.env")
CLERK_SK = ENV.get("CLERK_SECRET_KEY")
CH = {"Authorization": f"Bearer {CLERK_SK}", "User-Agent": "tez-tests", "Content-Type": "application/json"}
S = {}  # shared state
REG_PHONE, PENDING_PHONE = "+12015550181", "+12015550182"


def xff():
    return {"X-Forwarded-For": f"10.{random.randint(1,250)}.{random.randint(1,250)}.{random.randint(1,250)}"}


def h(tok):
    return {"Authorization": f"Bearer {tok}", **xff()}


def login(mobile, pin):
    # IP rate limit (10/5min, rightmost XFF) is shared by the whole suite -> wait & retry on IP-bucket 429
    for _ in range(12):
        r = requests.post(f"{API}/auth/login", json={"mobile": mobile, "pin": pin}, headers=xff(), timeout=20)
        if r.status_code == 429 and "Too many attempts" in r.text:
            time.sleep(30); continue
        return r
    return r


def clerk_token(phone):
    r = requests.get("https://api.clerk.com/v1/users", params={"phone_number": [phone]}, headers=CH, timeout=20)
    users = r.json() if r.status_code == 200 else []
    if users:
        u = users[0]
    else:
        r = requests.post("https://api.clerk.com/v1/users", json={"phone_number": [phone], "skip_password_requirement": True}, headers=CH, timeout=20)
        assert r.status_code == 200, r.text
        u = r.json()
    S.setdefault("clerk_users", set()).add(u["id"])
    s = requests.post("https://api.clerk.com/v1/sessions", json={"user_id": u["id"]}, headers=CH, timeout=20)
    assert s.status_code == 200, s.text
    t = requests.post(f"https://api.clerk.com/v1/sessions/{s.json()['id']}/tokens", headers=CH, timeout=20)
    assert t.status_code == 200, t.text
    return t.json()["jwt"]


def verify(phone):
    r = requests.post(f"{API}/auth/phone-verified", json={"clerk_token": clerk_token(phone)}, headers=xff(), timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    db = MongoClient(ENV["MONGO_URL"])[ENV["DB_NAME"]]
    for uid_ in S.get("created_user_ids", []):
        db.bookings.delete_many({"user_id": uid_}); db.memberships.delete_many({"user_id": uid_})
        db.households.delete_many({"user_id": uid_}); db.notifications.delete_many({"user_id": uid_})
        db.tez_messages.delete_many({"user_id": uid_}); db.tez_handoffs.delete_many({"user_id": uid_})
        db.users.delete_one({"id": uid_})
    for cid in S.get("clerk_users", set()):
        requests.delete(f"https://api.clerk.com/v1/users/{cid}", headers=CH, timeout=20)
    if S.get("orig_whatsapp") is not None and S.get("admin"):
        requests.put(f"{API}/admin/settings", json={"whatsapp_number": S["orig_whatsapp"]}, headers=h(S["admin"]), timeout=20)


# --- Auth: PIN login
def test_admin_and_customer_login():
    a = login("9028489568", "3070"); assert a.status_code == 200, a.text
    assert a.json()["user"]["role"] == "admin"; S["admin"] = a.json()["token"]
    c = login("+12015550142", "1234"); assert c.status_code == 200, c.text
    assert c.json()["user"]["role"] == "customer"; S["cust"] = c.json()["token"]
    assert "pin_hash" not in c.json()["user"]


def test_wrong_pin_401():
    r = login("+12015550142", "0000"); assert r.status_code == 401
    assert login("+12015550142", "1234").status_code == 200  # reset counter


def test_old_admin_inactive_403():
    r = login("9999999999", "2580"); assert r.status_code == 403 and "inactive" in r.json()["detail"], r.text


# --- Auth: Clerk OTP register / duplicate / lockout / reset
def test_register_via_clerk():
    v = verify(REG_PHONE)
    assert v["mobile"] == REG_PHONE and v["account_status"] == "none"
    r = requests.post(f"{API}/auth/register", json={"verification_token": v["verification_token"], "name": "TEST_Reg User",
                                                    "pin": "4321", "confirm_pin": "4321"}, headers=xff(), timeout=20)
    assert r.status_code == 200, r.text
    S["reg"] = r.json()["token"]; S.setdefault("created_user_ids", []).append(r.json()["user"]["id"])
    S["reg_vt"] = v["verification_token"]
    dup = requests.post(f"{API}/auth/register", json={"verification_token": v["verification_token"], "name": "TEST_Dup",
                                                      "pin": "4321", "confirm_pin": "4321"}, headers=xff(), timeout=20)
    assert dup.status_code == 409 and dup.json()["detail"] == "ACCOUNT_EXISTS"


def test_lockout_after_5_failures_then_reset_pin():
    codes = [login(REG_PHONE, "9999").status_code for _ in range(5)]
    assert codes == [401] * 5
    assert login(REG_PHONE, "4321").status_code == 429
    r = requests.post(f"{API}/auth/set-pin", json={"verification_token": verify(REG_PHONE)["verification_token"],
                                                   "pin": "5678", "confirm_pin": "5678"}, headers=xff(), timeout=20)
    assert r.status_code == 200, r.text
    old = requests.get(f"{API}/me", headers=h(S["reg"]), timeout=20)
    assert old.status_code == 401  # session_version bump invalidates old sessions
    l = login(REG_PHONE, "5678"); assert l.status_code == 200
    S["reg"] = l.json()["token"]


def test_admin_created_pending_activation():
    r = requests.post(f"{API}/admin/customers", json={"name": "TEST_Pending", "mobile": PENDING_PHONE}, headers=h(S["admin"]), timeout=20)
    assert r.status_code == 200, r.text
    S["created_user_ids"].append(r.json()["id"]); S["pending_id"] = r.json()["id"]
    assert r.json()["status"] == "pending_activation"
    inv = requests.post(f"{API}/admin/customers/{r.json()['id']}/invite", headers=h(S["admin"]), timeout=20)
    assert inv.status_code == 200 and "wa.me" in inv.json()["whatsapp_url"]
    l = login(PENDING_PHONE, "1111"); assert l.status_code == 403 and l.json()["detail"] == "ACTIVATION_REQUIRED"
    v = verify(PENDING_PHONE); assert v["account_status"] == "pending_activation"
    a = requests.post(f"{API}/auth/set-pin", json={"verification_token": v["verification_token"], "pin": "2468", "confirm_pin": "2468"},
                      headers=xff(), timeout=20)
    assert a.status_code == 200 and a.json()["user"]["status"] == "active"
    S["pend"] = a.json()["token"]


# --- Catalog / availability / quote / one-time booking (no Razorpay)
def test_catalog_and_availability():
    sv = requests.get(f"{API}/catalog/services", timeout=20).json()
    S["svc"] = next(s for s in sv if s["name"] == "Bathroom Care")
    S["plan"] = requests.get(f"{API}/catalog/plans", timeout=20).json()[0]
    av = requests.get(f"{API}/catalog/availability/{S['svc']['id']}", timeout=20).json()
    assert len(av) > 0 and av[0]["slots"]
    S["slots"] = [(d["date"], s["time"]) for d in av for s in d["slots"]]
    d = requests.get(f"{API}/catalog/services/{S['svc']['id']}", timeout=20).json()
    S["addons"] = d.get("addons", [])


def test_households_and_quote_gst_and_addon_limits():
    hh = requests.post(f"{API}/households", json={"name": "TEST_Home", "flat": "T-1", "society": "TEST Society", "locality": "Sector 54"},
                       headers=h(S["pend"]), timeout=20)
    assert hh.status_code in (200, 201), hh.text
    S["pend_hh"] = hh.json()["id"]
    q = requests.post(f"{API}/bookings/quote", json={"service_id": S["svc"]["id"], "household_id": S["pend_hh"]}, headers=h(S["pend"]), timeout=20)
    assert q.status_code == 200, q.text
    j = q.json(); assert j["covered"] is False
    assert abs(j["subtotal"] - 338) < 0.01 and abs(j["gst"] - 60.84) < 0.02 and abs(j["total"] - 398.84) < 0.02
    if S["addons"]:
        a = S["addons"][0]
        bad = requests.post(f"{API}/bookings/quote", json={"service_id": S["svc"]["id"], "household_id": S["pend_hh"],
                                                           "addons": [{"id": a["id"], "qty": int(a.get("max_qty") or 1) + 1}]}, headers=h(S["pend"]), timeout=20)
        assert bad.status_code == 400


def test_one_time_booking_503_no_pending():
    d, t = S["slots"][0]
    r = requests.post(f"{API}/bookings", json={"service_id": S["svc"]["id"], "household_id": S["pend_hh"], "date": d, "slot": t,
                                               "idempotency_key": "TEST_" + uuid.uuid4().hex}, headers=h(S["pend"]), timeout=20)
    assert r.status_code == 503 and "not configured" in r.json()["detail"]
    lst = requests.get(f"{API}/bookings", headers=h(S["pend"]), timeout=20).json()
    items = lst if isinstance(lst, list) else lst.get("bookings", lst.get("items", []))
    assert not any(b.get("status") == "pending_payment" for b in (items if isinstance(items, list) else []))


def test_membership_purchase_503():
    r = requests.post(f"{API}/memberships/purchase", json={"plan_id": S["plan"]["id"], "household_id": S["pend_hh"],
                                                           "idempotency_key": "TEST_" + uuid.uuid4().hex}, headers=h(S["pend"]), timeout=20)
    assert r.status_code == 503, r.text


# --- Tez concierge
def test_tez_member_only():
    r = requests.get(f"{API}/tez/context", headers=h(S["pend"]), timeout=20)
    assert r.status_code == 403 and r.json()["detail"] == "MEMBER_ONLY"


# --- Membership booking flow (TEST user)
def test_admin_membership_and_covered_booking():
    me = requests.get(f"{API}/me", headers=h(S["reg"]), timeout=20).json()
    uid_ = me.get("id") or me.get("user", {}).get("id")
    hh = requests.post(f"{API}/households", json={"name": "TEST_Home", "flat": "T-2", "society": "TEST Society", "locality": "Sector 54"},
                       headers=h(S["reg"]), timeout=20).json()
    S["reg_hh"] = hh["id"]
    m = requests.post(f"{API}/admin/memberships", json={"user_id": uid_, "household_id": hh["id"], "plan_id": S["plan"]["id"]},
                      headers=h(S["admin"]), timeout=20)
    assert m.status_code == 200, m.text
    S["mid"] = m.json().get("id") or m.json().get("membership", {}).get("id")
    dup = requests.post(f"{API}/memberships/purchase", json={"plan_id": S["plan"]["id"], "household_id": hh["id"],
                                                             "idempotency_key": "TEST_" + uuid.uuid4().hex}, headers=h(S["reg"]), timeout=20)
    assert dup.status_code == 409, dup.text
    q = requests.post(f"{API}/bookings/quote", json={"service_id": S["svc"]["id"], "household_id": hh["id"]}, headers=h(S["reg"]), timeout=20).json()
    assert q["covered"] is True and q["total"] == 0
    v0 = q["visits_remaining"]
    d, t = S["slots"][-1]
    b = requests.post(f"{API}/bookings", json={"service_id": S["svc"]["id"], "household_id": hh["id"], "date": d, "slot": t,
                                               "idempotency_key": "TEST_" + uuid.uuid4().hex}, headers=h(S["reg"]), timeout=20)
    assert b.status_code == 200, b.text
    bk = b.json()["booking"]; assert bk["status"] == "confirmed" and b.json()["payment"] is None
    S["bid"] = bk["id"]
    mem = requests.get(f"{API}/membership", headers=h(S["reg"]), timeout=20).json()
    S["mem_after_book"] = mem
    S["v0"] = v0
    assert mem["membership"]["visits_remaining"] == v0 - 1, mem["membership"].get("visits_remaining")


def test_tez_topics_and_handoff():
    ctx = requests.get(f"{API}/tez/context", headers=h(S["reg"]), timeout=20); assert ctx.status_code == 200, ctx.text
    r = requests.post(f"{API}/tez/message", json={"topic": "next"}, headers=h(S["reg"]), timeout=20).json()
    assert S["bid"] in str(r["messages"][1]["links"])
    r = requests.post(f"{API}/tez/message", json={"text": "TEST_ need help"}, headers=h(S["reg"]), timeout=20).json()
    S["orig_whatsapp"] = requests.get(f"{API}/admin/settings", headers=h(S["admin"]), timeout=20).json().get("whatsapp_number", "")
    if not S["orig_whatsapp"]:
        assert r["messages"][1]["whatsapp_url"] is None
    p = requests.put(f"{API}/admin/settings", json={"whatsapp_number": "+919812345678"}, headers=h(S["admin"]), timeout=20)
    assert p.status_code == 200, p.text
    r = requests.post(f"{API}/tez/message", json={"text": "TEST_ again"}, headers=h(S["reg"]), timeout=20).json()
    assert r["messages"][1]["whatsapp_url"].startswith("https://wa.me/919812345678")


def test_reschedule_and_cancel_returns_visit():
    d, t = S["slots"][-2]
    r = requests.post(f"{API}/bookings/{S['bid']}/reschedule", json={"date": d, "slot": t}, headers=h(S["reg"]), timeout=20)
    assert r.status_code == 200, r.text
    g = requests.get(f"{API}/bookings/{S['bid']}", headers=h(S["reg"]), timeout=20).json()
    gb = g.get("booking", g); assert gb["date"] == d and gb["slot"] == t
    c = requests.post(f"{API}/bookings/{S['bid']}/cancel", headers=h(S["reg"]), timeout=20); assert c.status_code == 200, c.text
    mem = requests.get(f"{API}/membership", headers=h(S["reg"]), timeout=20).json()
    S["mem_after_cancel"] = mem
    assert mem["membership"]["visits_remaining"] == S["v0"]  # cancel returns the visit


def test_admin_membership_actions():
    for a in ["pause", "resume", "renew", "cancel"]:
        r = requests.post(f"{API}/admin/memberships/{S['mid']}/action", json={"action": a}, headers=h(S["admin"]), timeout=20)
        assert r.status_code == 200, f"{a}: {r.text}"
    r = requests.post(f"{API}/admin/memberships/{S['mid']}/action", json={"action": "resume"}, headers=h(S["admin"]), timeout=20)
    assert r.status_code == 400


# --- FIX 3: stale pending_payment (>15 min) is expired on list and no longer blocks household removal
def test_stale_pending_expired_and_household_delete():
    from datetime import datetime, timedelta, timezone
    db = MongoClient(ENV["MONGO_URL"])[ENV["DB_NAME"]]
    me = requests.get(f"{API}/me", headers=h(S["reg"]), timeout=20).json()
    uid_ = me.get("id") or me.get("user", {}).get("id")
    bid = "TEST_" + uuid.uuid4().hex
    d, t = S["slots"][0]
    db.bookings.insert_one({"id": bid, "user_id": uid_, "household_id": S["reg_hh"], "service_id": S["svc"]["id"], "type": "one_time",
                            "status": "pending_payment", "payment_status": "pending", "date": d, "slot": t, "total": 1,
                            "created_at": (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()})
    lst = requests.get(f"{API}/bookings", headers=h(S["reg"]), timeout=20); assert lst.status_code == 200
    assert bid not in lst.text
    assert db.bookings.find_one({"id": bid})["status"] == "expired"
    db.bookings.update_one({"id": bid}, {"$set": {"status": "pending_payment"}})
    al = requests.get(f"{API}/admin/bookings", headers=h(S["admin"]), timeout=20); assert al.status_code == 200
    assert bid not in al.text and db.bookings.find_one({"id": bid})["status"] == "expired"
    db.bookings.update_one({"id": bid}, {"$set": {"status": "pending_payment"}})
    dl = requests.delete(f"{API}/households/{S['reg_hh']}", headers=h(S["reg"]), timeout=20)
    assert dl.status_code == 200, dl.text
    db.bookings.delete_one({"id": bid})


# --- Isolation & admin role
def test_data_isolation():
    r = requests.get(f"{API}/bookings/{S['bid']}", headers=h(S["cust"]), timeout=20); assert r.status_code == 404
    r = requests.put(f"{API}/households/{S['reg_hh']}", json={"flat": "X", "society": "Hack Soc", "locality": "Hack"}, headers=h(S["cust"]), timeout=20)
    assert r.status_code in (403, 404)
    hs = requests.get(f"{API}/households", headers=h(S["cust"]), timeout=20).json()
    assert S["reg_hh"] not in str(hs)


def test_admin_requires_admin_role():
    for p in ["stats", "customers", "bookings", "memberships", "settings", "catalog/services", "imports"]:
        assert requests.get(f"{API}/admin/{p}", headers=h(S["cust"]), timeout=20).status_code == 403, p
        assert requests.get(f"{API}/admin/{p}", headers=xff(), timeout=20).status_code == 401, p
        assert requests.get(f"{API}/admin/{p}", headers=h(S["admin"]), timeout=20).status_code == 200, p


def test_admin_bookings_and_catalog_crud():
    lst = requests.get(f"{API}/admin/bookings", params={"status": "cancelled"}, headers=h(S["admin"]), timeout=20)
    assert lst.status_code == 200
    r = requests.post(f"{API}/admin/catalog/addons", json={"name": "TEST_Addon", "price": 99, "gst_rate": 18, "max_qty": 2,
                                                           "service_ids": [S["svc"]["id"]], "active": False}, headers=h(S["admin"]), timeout=20)
    assert r.status_code == 200, r.text
    S["addon_id"] = r.json()["id"]
    u = requests.put(f"{API}/admin/catalog/addons/{S['addon_id']}", json={"price": 149}, headers=h(S["admin"]), timeout=20)
    assert u.status_code == 200 and u.json()["price"] == 149
    bad = requests.put(f"{API}/admin/catalog/services/{S['svc']['id']}", json={"gst_rate": 50}, headers=h(S["admin"]), timeout=20)
    assert bad.status_code == 400
    assert requests.get(f"{API}/admin/catalog/users", headers=h(S["admin"]), timeout=20).status_code == 404
    rr = requests.post(f"{API}/admin/reminders/run", headers=h(S["admin"]), timeout=30); assert rr.status_code == 200, rr.text


def test_csv_preview_import():
    sample = requests.get(f"{API}/admin/csv/sample", headers=h(S["admin"]), timeout=20); assert sample.status_code == 200
    hdr = sample.text.splitlines()[0]
    csv = hdr + "\nTEST_Csv One,+12015550183,,Home,C-1,TEST Soc,,Sector 1,Gurugram,,,1,,,\n" \
                "TEST_Csv Dup,+12015550183,,Home,C-2,TEST Soc,,Sector 1,Gurugram,,,1,,,\n" \
                "TEST_Bad,12,,Home,C-3,TEST Soc,,Sector 1,Gurugram,,,1,NoSuchPlan,,abc\n"
    p = requests.post(f"{API}/admin/csv/preview", json={"csv_text": csv}, headers=h(S["admin"]), timeout=20)
    assert p.status_code == 200, p.text
    S["csv_preview"] = p.json()
    assert p.json()["total"] == 3 and p.json()["invalid"] >= 2
    i = requests.post(f"{API}/admin/csv/import", json={"csv_text": csv, "file_name": "TEST.csv"}, headers=h(S["admin"]), timeout=30)
    assert i.status_code == 200, i.text
    j = i.json(); S["csv_import"] = j
    print("\nCSV_PREVIEW", [(r["row"], r["status"], r["errors"]) for r in p.json()["rows"]]); print("CSV_IMPORT", j)
    assert j.get("customers_created", j.get("summary", {}).get("customers_created")) == 1
    cs = requests.get(f"{API}/admin/customers", params={"q": "TEST_Csv"}, headers=h(S["admin"]), timeout=20).json()
    items = cs if isinstance(cs, list) else cs.get("items", cs.get("customers", []))
    for c in items:
        if c.get("mobile") == "+12015550183":
            S["created_user_ids"].append(c["id"])


def test_stats():
    r = requests.get(f"{API}/admin/stats", headers=h(S["admin"]), timeout=20); assert r.status_code == 200 and isinstance(r.json(), dict)


# --- FIX 4: spoofed X-Forwarded-For no longer bypasses login rate limit (run last; exhausts IP bucket)
def test_zz_rate_limit_not_bypassable_via_xff():
    codes = [requests.post(f"{API}/auth/login", json={"mobile": f"+9190000001{i:02d}", "pin": "1111"},
                           headers={"X-Forwarded-For": f"203.0.113.{i}"}, timeout=20).status_code for i in range(11)]
    print("\nRL", codes)
    assert 429 in codes
