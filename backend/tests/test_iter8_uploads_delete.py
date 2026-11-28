# Iteration 8: admin poster uploads (object storage, 16:9 crop) + permanent catalog delete (services/plans)
import io, os, uuid
import pytest, requests
from dotenv import dotenv_values
from pymongo import MongoClient
from PIL import Image

BASE_URL = (os.environ.get("EXPO_BACKEND_URL") or dotenv_values("/app/frontend/.env")["EXPO_PUBLIC_BACKEND_URL"]).rstrip("/")
API = BASE_URL + "/api"
_env = dotenv_values("/app/backend/.env")
mdb = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]

ADMIN = ("9028489568", "3070")
CUSTOMER = ("tester@example.com", "1111")
STATE = {}


def h(tok):
    return {"Authorization": f"Bearer {tok}"}


def login(i, p):
    r = requests.post(f"{API}/auth/login", json={"identifier": i, "pin": p}, timeout=20)
    if r.status_code != 200:
        pytest.skip(f"login failed {i}: {r.status_code} {r.text[:100]}")
    return r.json()["token"]


@pytest.fixture(scope="module")
def admin_tok():
    return login(*ADMIN)


@pytest.fixture(scope="module")
def cust_tok():
    return login(*CUSTOMER)


def png_bytes(w, h_, color=(10, 120, 60)):
    b = io.BytesIO()
    Image.new("RGB", (w, h_), color).save(b, "PNG")
    return b.getvalue()


# ---------------- uploads
def test_upload_requires_auth():
    r = requests.post(f"{API}/admin/uploads", files={"file": ("a.png", png_bytes(100, 100), "image/png")}, timeout=30)
    assert r.status_code in (401, 403)


def test_upload_non_admin_403(cust_tok):
    r = requests.post(f"{API}/admin/uploads", headers=h(cust_tok), files={"file": ("a.png", png_bytes(100, 100), "image/png")}, timeout=30)
    assert r.status_code == 403, r.text


def test_upload_non_image_400(admin_tok):
    r = requests.post(f"{API}/admin/uploads", headers=h(admin_tok), files={"file": ("a.txt", b"hello world not image", "text/plain")}, timeout=30)
    assert r.status_code == 400, r.text
    assert "image" in r.json()["detail"].lower()


def test_upload_portrait_image_and_fetch(admin_tok):
    r = requests.post(f"{API}/admin/uploads", headers=h(admin_tok), files={"file": ("TEST_poster.png", png_bytes(800, 1200), "image/png")}, timeout=120)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["url"] == f"/api/files/{d['id']}"
    STATE["upload_id"], STATE["upload_url"] = d["id"], d["url"]
    g = requests.get(f"{BASE_URL}{d['url']}", timeout=60)
    assert g.status_code == 200
    assert g.headers["content-type"].startswith("image/jpeg")
    img = Image.open(io.BytesIO(g.content))
    assert img.format == "JPEG" and img.size == (1600, 900)


def test_file_404_unknown():
    r = requests.get(f"{API}/files/does-not-exist-{uuid.uuid4().hex}", timeout=30)
    assert r.status_code == 404


# ---------------- delete services / plans
def test_create_service_with_image_then_delete(admin_tok):
    r = requests.post(f"{API}/admin/catalog/services", headers=h(admin_tok),
                      json={"name": f"TEST_Svc_{uuid.uuid4().hex[:5]}", "price": 199, "image_url": STATE.get("upload_url", "")}, timeout=20)
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert r.json()["image_url"] == STATE.get("upload_url", "")
    pub = requests.get(f"{API}/catalog/services", timeout=20).json()
    pub = pub if isinstance(pub, list) else pub.get("services", pub)
    assert any(s["id"] == sid for s in pub)
    d = requests.delete(f"{API}/admin/catalog/services/{sid}", headers=h(admin_tok), timeout=20)
    assert d.status_code == 200 and d.json() == {"ok": True}
    pub = requests.get(f"{API}/catalog/services", timeout=20).json()
    pub = pub if isinstance(pub, list) else pub.get("services", pub)
    assert not any(s["id"] == sid for s in pub)
    adm = requests.get(f"{API}/admin/catalog/services", headers=h(admin_tok), timeout=20).json()
    assert not any(s["id"] == sid for s in adm)
    # second delete -> 404
    assert requests.delete(f"{API}/admin/catalog/services/{sid}", headers=h(admin_tok), timeout=20).status_code == 404


def test_delete_service_with_confirmed_booking_409(admin_tok):
    r = requests.post(f"{API}/admin/catalog/services", headers=h(admin_tok), json={"name": "TEST_SvcBooked", "price": 99}, timeout=20)
    sid = r.json()["id"]
    bid = f"TEST_b_{uuid.uuid4().hex[:8]}"
    mdb.bookings.insert_one({"id": bid, "service_id": sid, "status": "confirmed", "user_id": "TEST_none", "date": "2099-01-01"})
    try:
        d = requests.delete(f"{API}/admin/catalog/services/{sid}", headers=h(admin_tok), timeout=20)
        assert d.status_code == 409, d.text
        mdb.bookings.update_one({"id": bid}, {"$set": {"status": "pending_payment", "created_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()}})
        assert requests.delete(f"{API}/admin/catalog/services/{sid}", headers=h(admin_tok), timeout=20).status_code == 409
        mdb.bookings.update_one({"id": bid}, {"$set": {"status": "completed"}})
        d = requests.delete(f"{API}/admin/catalog/services/{sid}", headers=h(admin_tok), timeout=20)
        assert d.status_code == 200, d.text
    finally:
        mdb.bookings.delete_one({"id": bid})
        mdb.services.delete_one({"id": sid})


def test_delete_plan_with_active_members_409(admin_tok):
    plans = requests.get(f"{API}/admin/catalog/plans", headers=h(admin_tok), timeout=20).json()
    with_members = [p for p in plans if mdb.memberships.find_one({"plan_id": p["id"], "status": {"$in": ["active", "paused"]}})]
    if not with_members:
        pytest.skip("no plan with active members")
    d = requests.delete(f"{API}/admin/catalog/plans/{with_members[0]['id']}", headers=h(admin_tok), timeout=20)
    assert d.status_code == 409, d.text
    assert requests.get(f"{API}/admin/catalog/plans", headers=h(admin_tok), timeout=20).json()  # still there


def test_delete_unknown_404_and_unknown_entity(admin_tok):
    assert requests.delete(f"{API}/admin/catalog/services/nope-{uuid.uuid4().hex}", headers=h(admin_tok), timeout=20).status_code == 404
    assert requests.delete(f"{API}/admin/catalog/widgets/x", headers=h(admin_tok), timeout=20).status_code == 404


def test_delete_non_admin_forbidden(cust_tok, admin_tok):
    r = requests.post(f"{API}/admin/catalog/services", headers=h(admin_tok), json={"name": "TEST_SvcPerm", "price": 99}, timeout=20)
    sid = r.json()["id"]
    try:
        d = requests.delete(f"{API}/admin/catalog/services/{sid}", headers=h(cust_tok), timeout=20)
        assert d.status_code in (401, 403)
    finally:
        requests.delete(f"{API}/admin/catalog/services/{sid}", headers=h(admin_tok), timeout=20)


def teardown_module(m):
    if STATE.get("upload_id"):
        mdb.uploads.update_one({"id": STATE["upload_id"]}, {"$set": {"deleted": True}})
