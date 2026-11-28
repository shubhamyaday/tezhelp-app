# Iteration 12: Service partners — admin CRUD/validation, availability by partner pool, auto-assign, reassign, partner job app, photos
import asyncio
import io
import random
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
import requests
from PIL import Image

from tests.test_iter6_razorpay_autopay import API, DB, login

BATH = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"
RAVI = "201e3d8a-92ea-4fe0-9b8a-7716a82e9824"
IST = timezone(timedelta(hours=5, minutes=30))
TODAY = datetime.now(IST).date()
TOMORROW = (TODAY + timedelta(days=1)).isoformat()
WEEK = {str(d): {"on": True, "start": "08:00", "end": "20:00"} for d in range(7)}
S = {}  # shared state + created ids for cleanup


def jpg():
    b = io.BytesIO()
    Image.new("RGB", (64, 64), (200, 30, 30)).save(b, "JPEG")
    return b.getvalue()


def avail(day=TOMORROW):
    r = requests.get(f"{API}/catalog/availability/{BATH}", timeout=20)
    assert r.status_code == 200
    d = next((x for x in r.json() if x["date"] == day), None)
    return {s["time"]: s["remaining"] for s in (d or {}).get("slots", [])}


def body(**kw):
    b = {"name": "TEST_Partner Two", "mobile": S["p2_mobile"], "pin": None, "photo_url": "", "categories": ["Bathroom"],
         "weekly": WEEK, "leave_dates": [], "active": True}
    b.update(kw)
    return b


@pytest.fixture(scope="module", autouse=True)
def setup_cleanup():
    S["admin"] = login("9028489568", "3070")
    S["member"] = login("+12015550142", "1234")
    S["tester"] = login("tester@example.com", "1111")
    S["ravi"] = login("9000011122", "4321")
    S["p2_mobile"] = f"90000{random.randint(10000, 99999)}"
    S["bookings"] = []
    yield
    a = S["admin"]
    for bid in S["bookings"]:
        requests.patch(f"{API}/admin/bookings/{bid}", json={"status": "cancelled"}, headers=a, timeout=20)
    if S.get("mongo_bid"):
        DB.bookings.delete_one({"id": S["mongo_bid"]})
    if S.get("p2"):
        requests.put(f"{API}/admin/partners/{S['p2']}", json=body(active=False), headers=a, timeout=20)
    DB.users.update_one({"id": RAVI}, {"$set": {"partner.online": True}})


# ---------- admin partner CRUD + validation
class TestAdminPartners:
    def test_create_requires_pin(self):
        r = requests.post(f"{API}/admin/partners", json=body(), headers=S["admin"])
        assert r.status_code == 400 and "PIN" in r.json()["detail"]

    def test_bad_pin_format(self):
        r = requests.post(f"{API}/admin/partners", json=body(pin="12"), headers=S["admin"])
        assert r.status_code == 422

    def test_duplicate_mobile(self):
        r = requests.post(f"{API}/admin/partners", json=body(pin="5678", mobile="9000011122"), headers=S["admin"])
        assert r.status_code == 409

    def test_bad_hours_and_leave(self):
        bad = dict(WEEK, **{"2": {"on": True, "start": "18:00", "end": "09:00"}})
        r = requests.post(f"{API}/admin/partners", json=body(pin="5678", weekly=bad), headers=S["admin"])
        assert r.status_code == 400
        r = requests.post(f"{API}/admin/partners", json=body(pin="5678", leave_dates=["2026-13-40"]), headers=S["admin"])
        assert r.status_code == 400
        assert not DB.users.find_one({"mobile": "+91" + S["p2_mobile"]})  # nothing half-created

    def test_create_and_get(self):
        r = requests.post(f"{API}/admin/partners", json=body(pin="5678"), headers=S["admin"])
        assert r.status_code == 200, r.text
        p = r.json()
        S["p2"] = p["id"]
        assert p["categories"] == ["Bathroom"] and p["online"] is True and "pin_hash" not in p
        g = requests.get(f"{API}/admin/partners/{p['id']}", headers=S["admin"]).json()
        assert g["name"] == "TEST_Partner Two" and g["weekly"]["0"]["start"] == "08:00" and g["jobs"] == []
        lst = requests.get(f"{API}/admin/partners", headers=S["admin"]).json()
        assert any(x["id"] == p["id"] and "jobs_today" in x for x in lst)
        cats = requests.get(f"{API}/admin/partner-categories", headers=S["admin"]).json()
        assert "Bathroom" in cats

    def test_partner_login_and_roles(self):
        S["p2tok"] = login(S["p2_mobile"], "5678")
        me = requests.get(f"{API}/partner/me", headers=S["p2tok"])
        assert me.status_code == 200 and me.json()["id"] == S["p2"]
        for who in ("member", "admin", "tester"):
            assert requests.get(f"{API}/partner/jobs", headers=S[who]).status_code == 403
            assert requests.put(f"{API}/partner/online", json={"online": False}, headers=S[who]).status_code == 403
        assert requests.get(f"{API}/admin/partners", headers=S["p2tok"]).status_code == 403
        assert requests.get(f"{API}/partner/me").status_code == 401

    def test_pin_reset_revokes_session(self):
        r = requests.put(f"{API}/admin/partners/{S['p2']}", json=body(pin="2468"), headers=S["admin"])
        assert r.status_code == 200
        assert requests.get(f"{API}/partner/me", headers=S["p2tok"]).status_code == 401
        assert requests.post(f"{API}/auth/login", json={"identifier": S["p2_mobile"], "pin": "5678"}).status_code == 401
        S["p2tok"] = login(S["p2_mobile"], "2468")
        assert requests.get(f"{API}/partner/me", headers=S["p2tok"]).status_code == 200


# ---------- availability driven by partner pool
class TestAvailability:
    def test_pool_counts(self):
        both = avail()
        assert both, "no slots tomorrow"
        S["slot"] = next(t for t, n in both.items() if n >= 2)
        # P2 offline -> one less
        assert requests.put(f"{API}/partner/online", json={"online": False}, headers=S["p2tok"]).json() == {"online": False}
        one = avail()
        assert one.get(S["slot"]) == both[S["slot"]] - 1
        # both offline -> category slots disappear
        DB.users.update_one({"id": RAVI}, {"$set": {"partner.online": False}})
        assert avail() == {}
        DB.users.update_one({"id": RAVI}, {"$set": {"partner.online": True}})
        requests.put(f"{API}/partner/online", json={"online": True}, headers=S["p2tok"])
        assert avail() == both

    def test_leave_and_hours(self):
        base = avail()
        r = requests.put(f"{API}/admin/partners/{S['p2']}", json=body(leave_dates=[TOMORROW]), headers=S["admin"])
        assert r.status_code == 200 and r.json()["leave_dates"] == [TOMORROW]
        assert all(avail().get(t, 0) == n - 1 for t, n in base.items())
        wd = str(date.fromisoformat(TOMORROW).weekday())
        wk = dict(WEEK, **{wd: {"on": True, "start": "10:00", "end": "12:00"}})
        requests.put(f"{API}/admin/partners/{S['p2']}", json=body(weekly=wk), headers=S["admin"])
        now = avail()
        assert now.get("10:00") == base.get("10:00")  # 10:00-11:00 fits
        assert now.get("12:00", 0) == base.get("12:00", 0) - 1  # 12:00 start is outside 10-12 window
        requests.put(f"{API}/admin/partners/{S['p2']}", json=body(), headers=S["admin"])
        assert avail() == base

    def test_fallback_without_partners(self):
        import sys
        sys.path.insert(0, "/app/backend")
        import core
        from motor.motor_asyncio import AsyncIOMotorClient
        from tests.test_iter6_razorpay_autopay import _ENV

        async def run():
            core.db = AsyncIOMotorClient(_ENV["MONGO_URL"])[_ENV["DB_NAME"]]
            return await core.availability({"id": "TEST_x", "category": "TEST_NoPartnersCat", "duration_mins": 60, "slot_capacity": 2}, 3)
        out = asyncio.run(run())
        assert out and all(s["remaining"] <= 2 for d in out for s in d["slots"])
        assert any(s["remaining"] == 2 for d in out for s in d["slots"])


# ---------- auto-assign, admin reassign, partner job app
class TestJobs:
    def test_free_booking_auto_assigns(self):
        hh = "3109334e-6780-441f-9c23-97b0388271a2"
        before = avail()[S["slot"]]
        r = requests.post(f"{API}/bookings", json={"service_id": BATH, "household_id": hh, "date": TOMORROW, "slot": S["slot"],
                                                   "idempotency_key": "TEST_" + uuid.uuid4().hex, "notes": "TEST_ partner job"},
                          headers=S["member"])
        assert r.status_code == 200, r.text
        b = r.json()["booking"]
        if b["status"] != "confirmed":
            S["bookings"].append(b["id"])
            pytest.skip(f"member booking not free: total={b['total']}")
        S["bid"] = b["id"]
        S["bookings"].append(b["id"])
        d = requests.get(f"{API}/bookings/{b['id']}", headers=S["member"]).json()
        assert d["assigned_to"] in (RAVI, S["p2"]) and d["assigned_name"] and d["progress"] == "assigned"
        S["first"] = d["assigned_to"]
        assert avail().get(S["slot"], 0) == before - 1
        n = DB.notifications.find_one({"user_id": d["assigned_to"], "title": "New job assigned", "body": {"$regex": TOMORROW}})
        assert n

    def test_admin_partner_list_and_reassign(self):
        bid = S.get("bid") or pytest.skip("no booking")
        lst = requests.get(f"{API}/admin/bookings/{bid}/partners", headers=S["admin"]).json()
        ids = {p["id"]: p["free"] for p in lst}
        assert ids.get(S["p2"]) is True and ids.get(RAVI) is True
        assert requests.patch(f"{API}/admin/bookings/{bid}", json={"assigned_to": "nope"}, headers=S["admin"]).status_code == 400
        r = requests.patch(f"{API}/admin/bookings/{bid}", json={"assigned_to": ""}, headers=S["admin"])
        assert r.status_code == 200 and r.json()["assigned_to"] == "" and r.json()["assigned_name"] == ""
        r = requests.patch(f"{API}/admin/bookings/{bid}", json={"assigned_to": S["p2"]}, headers=S["admin"])
        assert r.status_code == 200 and r.json()["assigned_to"] == S["p2"] and r.json()["assigned_name"] == "TEST_Partner Two"

    def test_partner_jobs_and_isolation(self):
        bid = S.get("bid") or pytest.skip("no booking")
        j = requests.get(f"{API}/partner/jobs", headers=S["p2tok"]).json()
        assert any(x["id"] == bid for x in j["upcoming"]) and set(j) == {"today", "upcoming", "recent"}
        job = next(x for x in j["upcoming"] if x["id"] == bid)
        assert job["customer_mobile"] and job["address"]
        assert requests.post(f"{API}/partner/jobs/{bid}/progress", json={"step": "on_the_way"}, headers=S["ravi"]).status_code == 404
        f = {"file": ("a.jpg", jpg(), "image/jpeg")}
        assert requests.post(f"{API}/partner/jobs/{bid}/photos?kind=before", files=f, headers=S["ravi"]).status_code == 404

    def test_progress_flow(self):
        bid = S.get("bid") or pytest.skip("no booking")
        h = S["p2tok"]
        p = lambda s: requests.post(f"{API}/partner/jobs/{bid}/progress", json={"step": s}, headers=h)
        # future-day job: no progress step is allowed until the job's day (iteration 13 rule)
        assert p("on_the_way").status_code == 400
        assert p("started").status_code == 400
        DB.bookings.update_one({"id": bid}, {"$set": {"date": TODAY.isoformat()}})
        assert p("started").status_code == 400  # must be on the way first
        r = p("on_the_way")
        assert r.status_code == 200 and r.json()["progress"] == "on_the_way"
        assert p("on_the_way").status_code == 400  # repeat
        r = p("started")
        assert r.status_code == 200 and r.json()["status"] == "in_progress"
        assert p("started").status_code == 400
        assert p("bogus").status_code == 422
        r = p("completed")
        assert r.status_code == 200 and r.json()["status"] == "completed"
        assert p("completed").status_code == 400
        d = requests.get(f"{API}/bookings/{bid}", headers=S["member"]).json()
        assert d["progress"] == "completed" and d["status"] == "completed"

    def test_skip_step_rejected(self):
        # TEST booking inserted directly, assigned to P2, today; skipping on_the_way should be refused per spec
        bid = "TEST_" + uuid.uuid4().hex
        S["mongo_bid"] = bid
        DB.bookings.insert_one({"id": bid, "code": "TZTEST1", "user_id": "71f39636-d51f-4cf3-a985-819fbf4c4775", "service_id": BATH,
                                "service_name": "Bathroom Care", "date": TODAY.isoformat(), "slot": "18:00", "duration_mins": 60,
                                "status": "confirmed", "assigned_to": S["p2"], "assigned_name": "TEST_Partner Two", "progress": "assigned",
                                "household_snapshot": {}, "history": [], "created_at": datetime.now(timezone.utc).isoformat()})
        r = requests.post(f"{API}/partner/jobs/{bid}/progress", json={"step": "completed"}, headers=S["p2tok"])
        S["skip_status"] = r.status_code
        assert r.status_code == 400, f"assigned -> completed (skipping on_the_way/started) returned {r.status_code}"

    def test_photos(self):
        bid = S.get("bid") or pytest.skip("no booking")
        for kind in ("before", "after"):
            r = requests.post(f"{API}/partner/jobs/{bid}/photos?kind={kind}", files={"file": ("a.jpg", jpg(), "image/jpeg")}, headers=S["p2tok"])
            assert r.status_code == 200, r.text
            assert r.json()["kind"] == kind and r.json()["url"]
        assert requests.post(f"{API}/partner/jobs/{bid}/photos?kind=middle", files={"file": ("a.jpg", jpg(), "image/jpeg")},
                             headers=S["p2tok"]).status_code == 422
        d = requests.get(f"{API}/bookings/{bid}", headers=S["member"]).json()
        assert [p["kind"] for p in d["photos"]] == ["before", "after"]
        url = d["photos"][0]["url"]
        img = requests.get(API[:-4] + url if url.startswith("/") else url, headers=S["member"])
        assert img.status_code == 200 and img.headers["content-type"].startswith("image")

    def test_inactive_partner_blocked(self):
        tok = S["p2tok"]
        r = requests.put(f"{API}/admin/partners/{S['p2']}", json=body(active=False), headers=S["admin"])
        assert r.status_code == 200 and r.json()["status"] == "inactive"
        assert requests.get(f"{API}/partner/me", headers=tok).status_code == 401
        assert requests.post(f"{API}/auth/login", json={"identifier": S["p2_mobile"], "pin": "2468"}).status_code == 403
        lst = requests.get(f"{API}/admin/bookings/{S['bid']}/partners", headers=S["admin"]).json() if S.get("bid") else []
        assert all(p["id"] != S["p2"] for p in lst)

    def test_memberships_admin_list(self):
        lst = requests.get(f"{API}/admin/memberships", headers=S["admin"]).json()
        m = next(x for x in lst if x.get("customer_mobile") == "+12015550142")
        for k in ("end_date", "autopay", "bookings_count", "paid_total", "last_payment", "customer_name"):
            assert k in m, k
