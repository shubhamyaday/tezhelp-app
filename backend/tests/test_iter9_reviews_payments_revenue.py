# Iteration 9: service reviews (admin-moderated), payment history + GST invoices, admin revenue, pre-launch fixes
import uuid
from datetime import datetime, timezone

import pytest
import requests

from tests.test_iter6_razorpay_autopay import API, DB, hook, login

BATH = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"
S = {}


@pytest.fixture(scope="module")
def admin():
    return login("9028489568", "3070")


@pytest.fixture(scope="module")
def nm():
    return login("tester@example.com", "1111")


@pytest.fixture(scope="module")
def member():
    return login("+12015550142", "1234")


@pytest.fixture(scope="module")
def tester_id():
    return DB.users.find_one({"email": "tester@example.com"}, {"id": 1})["id"]


@pytest.fixture(scope="module")
def booking(nm, tester_id):
    """TEST booking for tester (pending_payment via API) -> later forced to completed in Mongo."""
    hh = requests.post(f"{API}/households", headers=nm, json={"name": "TEST_Iter9Home", "flat": "T-9", "society": "TEST Soc",
                                                             "locality": "Telibagh", "city": "Lucknow", "pincode": "226002"}, timeout=20).json()
    av = requests.get(f"{API}/catalog/availability/{BATH}", timeout=20).json()
    days = av.get("days", av) if isinstance(av, dict) else av
    slot = next(((d["date"], s.get("time") or s.get("slot")) for d in days for s in d.get("slots", []) if s.get("available", True)), None)
    if not slot:
        pytest.skip("no slot")
    r = requests.post(f"{API}/bookings", headers=nm, json={"service_id": BATH, "household_id": hh["id"], "units": 1, "date": slot[0],
                                                           "slot": slot[1], "idempotency_key": f"TEST_{uuid.uuid4().hex}"}, timeout=30)
    assert r.status_code == 200, r.text
    b = r.json()["booking"]
    yield b
    DB.reviews.delete_many({"booking_id": b["id"]})
    DB.bookings.delete_one({"id": b["id"]})
    if S.get("order_id"):
        DB.orders.delete_one({"id": S["order_id"]})
        DB.invoices.delete_one({"payment_id": f"o_{S['order_id']}"})
    requests.delete(f"{API}/households/{hh['id']}", headers=nm, timeout=20)


# ---------------------------------------------------------------- reviews
class TestReviews:
    def test_review_requires_completed(self, nm, booking):
        r = requests.post(f"{API}/bookings/{booking['id']}/review", headers=nm, json={"rating": 5, "comment": "x"}, timeout=20)
        assert r.status_code == 400, r.text

    def test_review_rating_validation(self, nm, booking):
        DB.bookings.update_one({"id": booking["id"]}, {"$set": {"status": "completed"}})
        for bad in (0, 6):
            assert requests.post(f"{API}/bookings/{booking['id']}/review", headers=nm, json={"rating": bad}, timeout=20).status_code == 422

    def test_review_non_owner_rejected(self, member, booking):
        r = requests.post(f"{API}/bookings/{booking['id']}/review", headers=member, json={"rating": 4}, timeout=20)
        assert r.status_code in (403, 404), r.text

    def test_review_create_pending_and_get(self, nm, booking):
        before = next(x for x in requests.get(f"{API}/catalog/services", timeout=20).json() if x["id"] == BATH)
        S["rating_before"] = (before.get("rating_avg"), before.get("rating_count"))
        r = requests.post(f"{API}/bookings/{booking['id']}/review", headers=nm, json={"rating": 4, "comment": "  TEST_great job  "}, timeout=20)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["status"] == "pending" and d["rating"] == 4 and d["comment"] == "TEST_great job" and "_id" not in d
        S["review_id"] = d["id"]
        g = requests.get(f"{API}/bookings/{booking['id']}/review", headers=nm, timeout=20).json()
        assert g["id"] == d["id"] and g["status"] == "pending"

    def test_review_duplicate_409(self, nm, booking):
        r = requests.post(f"{API}/bookings/{booking['id']}/review", headers=nm, json={"rating": 3}, timeout=20)
        assert r.status_code == 409

    def test_pending_not_public(self):
        pub = requests.get(f"{API}/catalog/services/{BATH}/reviews", timeout=20).json()
        assert S["review_id"] not in [x["id"] for x in pub]
        svc = next(x for x in requests.get(f"{API}/catalog/services", timeout=20).json() if x["id"] == BATH)
        assert (svc.get("rating_avg"), svc.get("rating_count")) == S["rating_before"]

    def test_admin_reviews_forbidden_for_customer(self, nm):
        assert requests.get(f"{API}/admin/reviews", headers=nm, timeout=20).status_code == 403
        assert requests.put(f"{API}/admin/reviews/{S['review_id']}", headers=nm, json={"status": "approved"}, timeout=20).status_code == 403

    def test_admin_list_and_approve(self, admin):
        lst = requests.get(f"{API}/admin/reviews", headers=admin, timeout=20).json()
        assert S["review_id"] in [x["id"] for x in lst]
        assert requests.put(f"{API}/admin/reviews/{S['review_id']}", headers=admin, json={"status": "bogus"}, timeout=20).status_code == 422
        assert requests.put(f"{API}/admin/reviews/nope", headers=admin, json={"status": "approved"}, timeout=20).status_code == 404
        r = requests.put(f"{API}/admin/reviews/{S['review_id']}", headers=admin, json={"status": "approved"}, timeout=20)
        assert r.status_code == 200
        pub = requests.get(f"{API}/catalog/services/{BATH}/reviews", timeout=20).json()
        mine = next(x for x in pub if x["id"] == S["review_id"])
        assert mine["rating"] == 4 and "user_id" not in mine
        svc = next(x for x in requests.get(f"{API}/catalog/services", timeout=20).json() if x["id"] == BATH)
        assert (svc.get("rating_count") or 0) == (S["rating_before"][1] or 0) + 1 and svc.get("rating_avg") is not None

    def test_admin_hide(self, admin):
        assert requests.put(f"{API}/admin/reviews/{S['review_id']}", headers=admin, json={"status": "hidden"}, timeout=20).status_code == 200
        assert S["review_id"] not in [x["id"] for x in requests.get(f"{API}/catalog/services/{BATH}/reviews", timeout=20).json()]
        svc = next(x for x in requests.get(f"{API}/catalog/services", timeout=20).json() if x["id"] == BATH)
        assert (svc.get("rating_avg"), svc.get("rating_count")) == S["rating_before"]


# ---------------------------------------------------------------- payments + invoices + revenue
class TestPaymentsRevenue:
    def test_revenue_forbidden_for_customer(self, nm):
        assert requests.get(f"{API}/admin/revenue", headers=nm, timeout=20).status_code == 403

    def test_revenue_shape(self, admin):
        d = requests.get(f"{API}/admin/revenue", headers=admin, timeout=20).json()
        assert len(d["months"]) == 6 and d["months"][0]["month"] == datetime.now(timezone.utc).strftime("%Y-%m")
        for f in ("membership_income", "booking_income", "bookings", "platform_fees", "membership_payments"):
            assert f in d["total"]
        assert isinstance(d["active_members"], int) and isinstance(d["autopay_members"], int)
        S["rev_before"] = d["months"][0]["booking_income"]

    def test_paid_order_listed(self, nm, booking, tester_id):
        oid = f"TEST_{uuid.uuid4().hex[:10]}"
        S["order_id"] = oid
        now = datetime.now(timezone.utc).isoformat()
        DB.orders.insert_one({"id": oid, "user_id": tester_id, "kind": "booking", "ref_id": booking["id"], "status": "PAID", "amount": booking["total"],
                              "description": f"TEST {booking.get('service_name')}", "created_at": now, "paid_at": now, "razorpay_payment_id": "pay_TESTiter9"})
        lst = requests.get(f"{API}/payments", headers=nm, timeout=20).json()
        p = next(x for x in lst if x["id"] == f"o_{oid}")
        assert p["amount"] == round(booking["total"], 2) and round(p["taxable"] + p["gst"], 2) == p["amount"] and p["gst"] > 0
        assert all(round(x["taxable"] + x["gst"], 2) == x["amount"] for x in lst)
        assert any(x.get("autopay") for x in lst), "tester has autopay logs; expected autopay rows"

    def test_payments_own_only(self, member):
        lst = requests.get(f"{API}/payments", headers=member, timeout=20).json()
        assert f"o_{S['order_id']}" not in [x["id"] for x in lst]

    def test_revenue_includes_order(self, admin, booking):
        d = requests.get(f"{API}/admin/revenue", headers=admin, timeout=20).json()
        assert round(d["months"][0]["booking_income"] - S["rev_before"], 2) == round(booking["total"], 2)

    def test_invoice_link_and_pdf(self, nm):
        pid = f"o_{S['order_id']}"
        r = requests.post(f"{API}/payments/{pid}/invoice-link", headers=nm, timeout=20)
        assert r.status_code == 200 and "token=" in r.json()["url"]
        base = API[:-4]
        pdf = requests.get(base + r.json()["url"], timeout=30)
        assert pdf.status_code == 200 and pdf.headers["content-type"].startswith("application/pdf") and pdf.content[:4] == b"%PDF"
        cd = pdf.headers.get("content-disposition", "")
        assert "TH-2026-27-" in cd, cd
        pdf2 = requests.get(base + requests.post(f"{API}/payments/{pid}/invoice-link", headers=nm, timeout=20).json()["url"], timeout=30)
        assert pdf2.headers.get("content-disposition") == cd  # stable invoice number
        S["token_url"] = r.json()["url"]

    def test_invoice_bad_tokens(self, nm, member):
        pid = f"o_{S['order_id']}"
        base = API[:-4]
        assert requests.get(f"{API}/payments/{pid}/invoice.pdf?token=garbage", timeout=20).status_code == 401
        other = next((x["id"] for x in requests.get(f"{API}/payments", headers=nm, timeout=20).json() if x["id"] != pid), None)
        if other:  # token minted for pid used on a different pid
            tok = S["token_url"].split("token=")[1]
            assert requests.get(f"{API}/payments/{other}/invoice.pdf?token={tok}", timeout=20).status_code == 401
        assert requests.post(f"{API}/payments/{pid}/invoice-link", headers=member, timeout=20).status_code == 404
        assert requests.post(f"{API}/payments/{pid}/invoice-link", timeout=20).status_code in (401, 403)
        assert base


# ---------------------------------------------------------------- fixes
class TestFixes:
    def test_plan_total_99(self):
        p = requests.get(f"{API}/catalog/plans", timeout=20).json()[0]
        assert p["total"] == 99.0 and p["quote"]["due_today"] == 99.0 and round(p["quote"]["subtotal"] + p["quote"]["gst"], 2) == 99.0

    def test_member_price_null_clears(self, admin):
        r = requests.put(f"{API}/admin/catalog/services/{BATH}", headers=admin, json={"member_price": None}, timeout=20)
        try:
            assert r.status_code == 200, r.text
            svc = next(x for x in requests.get(f"{API}/catalog/services", timeout=20).json() if x["id"] == BATH)
            assert svc.get("member_price") is None
        finally:
            requests.put(f"{API}/admin/catalog/services/{BATH}", headers=admin, json={"member_price": 249}, timeout=20)
        assert next(x for x in requests.get(f"{API}/catalog/services", timeout=20).json() if x["id"] == BATH)["member_price"] == 249

    def test_plan_unknown_service_400(self, admin):
        pid = requests.get(f"{API}/catalog/plans", timeout=20).json()[0]["id"]
        r = requests.put(f"{API}/admin/catalog/plans/{pid}", headers=admin,
                         json={"items": [{"service_id": "TEST_nope", "units": 1, "visits_per_month": 1}]}, timeout=20)
        assert r.status_code == 400, r.text
        assert requests.get(f"{API}/catalog/plans", timeout=20).json()[0]["total"] == 99.0

    def test_tez_simple_member_answers(self, nm):
        if requests.get(f"{API}/membership", headers=nm, timeout=20).json().get("membership"):
            pytest.skip("tester already member")
        plan = requests.get(f"{API}/catalog/plans", timeout=20).json()[0]
        p = requests.post(f"{API}/memberships/purchase", headers=nm, json={"plan_id": plan["id"], "household_id": None,
                                                                           "idempotency_key": f"TEST_{uuid.uuid4().hex}"}, timeout=40).json()
        assert hook("subscription.charged", p["payment"]["subscription_id"], payment_id=f"pay_TEST{uuid.uuid4().hex[:10]}").status_code == 200
        m = requests.get(f"{API}/membership", headers=nm, timeout=20).json()["membership"]
        try:
            ctx = requests.get(f"{API}/tez/context", headers=nm, timeout=20).json()
            assert ctx["membership"]["plan_name"]
            bad = {}
            for t in ("includes", "visits", "next", "how_to_book", "renewal"):
                txt = requests.post(f"{API}/tez/message", headers=nm, json={"topic": t}, timeout=20).json()
                txt = str(txt)
                if "0 visit(s)" in txt or "used all" in txt:
                    bad[t] = txt[:200]
            assert not bad, bad
        finally:
            requests.post(f"{API}/memberships/autopay/cancel", headers=nm, timeout=40)
            DB.memberships.update_one({"id": m["id"]}, {"$set": {"status": "cancelled"}})
