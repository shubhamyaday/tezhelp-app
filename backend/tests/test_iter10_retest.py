# Iteration 10: retest of iteration 9 fixes (unique indexes/races, overview revenue, place of supply, GSTIN validation, Tez ₹99 topics, member_price null)
import re
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
import requests

from tests.test_iter6_razorpay_autopay import API, DB, hook, login

BATH = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"
BASE = API[:-4]


@pytest.fixture(scope="module")
def admin():
    return login("9028489568", "3070")


@pytest.fixture(scope="module")
def nm():
    return login("tester@example.com", "1111")


@pytest.fixture(scope="module")
def tester_id():
    return DB.users.find_one({"email": "tester@example.com"}, {"id": 1})["id"]


def pdf_text(content: bytes) -> str:
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", content, re.S):
        try:
            out.append(zlib.decompress(m.group(1)).decode("latin-1"))
        except Exception:
            out.append(m.group(1).decode("latin-1", "replace"))
    return "".join(re.findall(r"\((.*?)\)\s*Tj", "\n".join(out))) + "\n" + "\n".join(out)


@pytest.fixture
def paid_booking(tester_id):
    """Factory: TEST completed booking + PAID booking order for tester with a given pincode snapshot."""
    made = []

    def make(pincode, city):
        bid, oid = f"TEST_{uuid.uuid4().hex[:10]}", f"TEST_{uuid.uuid4().hex[:10]}"
        now = datetime.now(timezone.utc).isoformat()
        DB.bookings.insert_one({"id": bid, "user_id": tester_id, "status": "completed", "service_id": "TEST_svc", "service_name": "TEST svc",
                                "created_at": now, "gst": 18.0, "lines": [{"name": "TEST line", "qty": 1, "amount": 100.0, "gst": 18.0}],
                                "household_snapshot": {"flat": "T-1", "society": "TEST", "city": city, "pincode": pincode}})
        DB.orders.insert_one({"id": oid, "user_id": tester_id, "kind": "booking", "ref_id": bid, "status": "PAID", "amount": 118.0,
                              "description": "TEST invoice", "created_at": now, "paid_at": now, "razorpay_payment_id": "pay_TESTiter10"})
        made.append((bid, oid))
        return bid, oid

    yield make
    for bid, oid in made:
        DB.reviews.delete_many({"booking_id": bid})
        DB.invoices.delete_many({"payment_id": f"o_{oid}"})
        DB.orders.delete_one({"id": oid})
        DB.bookings.delete_one({"id": bid})


# ---------------------------------------------------------------- unique indexes + races
class TestRaces:
    def test_unique_indexes_exist(self):
        ri = DB.reviews.index_information()
        ii = DB.invoices.index_information()
        assert any(v.get("unique") and v["key"] == [("booking_id", 1)] for v in ri.values()), ri
        assert any(v.get("unique") and v["key"] == [("payment_id", 1)] for v in ii.values()), ii

    def test_concurrent_reviews_single(self, nm, paid_booking):
        bid, _ = paid_booking("226002", "Lucknow")
        with ThreadPoolExecutor(8) as ex:
            codes = list(ex.map(lambda _: requests.post(f"{API}/bookings/{bid}/review", headers=nm, json={"rating": 5}, timeout=20).status_code, range(8)))
        assert sorted(codes) == [200] + [409] * 7, codes
        assert DB.reviews.count_documents({"booking_id": bid}) == 1

    def test_concurrent_first_invoice_single_number(self, nm, paid_booking):
        _, oid = paid_booking("226002", "Lucknow")
        pid = f"o_{oid}"
        urls = [requests.post(f"{API}/payments/{pid}/invoice-link", headers=nm, timeout=20).json()["url"] for _ in range(6)]
        with ThreadPoolExecutor(6) as ex:
            res = list(ex.map(lambda u: requests.get(BASE + u, timeout=30), urls))
        assert all(r.status_code == 200 for r in res), [r.status_code for r in res]
        cds = {r.headers.get("content-disposition") for r in res}
        assert len(cds) == 1, cds
        assert DB.invoices.count_documents({"payment_id": pid}) == 1


# ---------------------------------------------------------------- place of supply
class TestPlaceOfSupply:
    def _text(self, nm, oid):
        url = requests.post(f"{API}/payments/o_{oid}/invoice-link", headers=nm, timeout=20).json()["url"]
        r = requests.get(BASE + url, timeout=30)
        assert r.status_code == 200 and r.content[:4] == b"%PDF"
        return pdf_text(r.content)

    def test_dehradun_igst(self, nm, paid_booking):
        _, oid = paid_booking("248001", "Dehradun")
        t = self._text(nm, oid)
        assert "IGST" in t and "CGST" not in t and "SGST" not in t, t[:600]

    def test_lucknow_cgst_sgst(self, nm, paid_booking):
        _, oid = paid_booking("226002", "Lucknow")
        t = self._text(nm, oid)
        assert "CGST" in t and "SGST" in t and "IGST" not in t, t[:600]


# ---------------------------------------------------------------- overview revenue includes autopay
class TestOverviewRevenue:
    def test_overview_matches_revenue(self, admin):
        st = requests.get(f"{API}/admin/stats", headers=admin, timeout=20).json()
        rv = requests.get(f"{API}/admin/revenue?months=24", headers=admin, timeout=20).json()
        autopay = sum(p["amount"] for p in DB.payments_log.find({"kind": "autopay"}, {"amount": 1}))
        assert autopay > 0
        assert round(st["revenue_membership"], 2) == round(rv["total"]["membership_income"], 2), (st, rv["total"])
        assert round(st["revenue_bookings"], 2) == round(rv["total"]["booking_income"], 2)
        assert round(st["revenue_total"], 2) == round(rv["total"]["membership_income"] + rv["total"]["booking_income"], 2)
        m0 = rv["months"][0]
        assert round(st["revenue_month"], 2) == round(m0["membership_income"] + m0["booking_income"], 2), (st["revenue_month"], m0)


# ---------------------------------------------------------------- GSTIN validation
class TestGstin:
    def test_gstin(self, admin):
        orig = requests.get(f"{API}/admin/settings", headers=admin, timeout=20).json()["business_gstin"]
        try:
            for bad in ("12345", "09ASUPY0435F1X7", "AAASUPY0435F1Z7"):
                r = requests.put(f"{API}/admin/settings", headers=admin, json={"business_gstin": bad}, timeout=20)
                assert r.status_code == 400, (bad, r.status_code, r.text)
            r = requests.put(f"{API}/admin/settings", headers=admin, json={"business_gstin": " 09abcde1234f1z5 "}, timeout=20)
            assert r.status_code == 200, r.text
            assert requests.get(f"{API}/admin/settings", headers=admin, timeout=20).json()["business_gstin"] == "09ABCDE1234F1Z5"
        finally:
            requests.put(f"{API}/admin/settings", headers=admin, json={"business_gstin": "09ASUPY0435F1Z7"}, timeout=20)
        assert requests.get(f"{API}/admin/settings", headers=admin, timeout=20).json()["business_gstin"] == "09ASUPY0435F1Z7"
        assert orig == "09ASUPY0435F1Z7"


# ---------------------------------------------------------------- member_price null via API
class TestMemberPrice:
    def test_null_then_restore(self, admin):
        try:
            r = requests.put(f"{API}/admin/catalog/services/{BATH}", headers=admin, json={"member_price": None}, timeout=20)
            assert r.status_code == 200, r.text
            assert next(x for x in requests.get(f"{API}/catalog/services", timeout=20).json() if x["id"] == BATH).get("member_price") is None
        finally:
            requests.put(f"{API}/admin/catalog/services/{BATH}", headers=admin, json={"member_price": 249}, timeout=20)
        assert next(x for x in requests.get(f"{API}/catalog/services", timeout=20).json() if x["id"] == BATH)["member_price"] == 249


# ---------------------------------------------------------------- Tez for ₹99 member
class TestTezSimple:
    def test_topics_and_how_to_book(self, nm):
        if requests.get(f"{API}/membership", headers=nm, timeout=20).json().get("membership"):
            pytest.skip("tester already member")
        plan = requests.get(f"{API}/catalog/plans", timeout=20).json()[0]
        p = requests.post(f"{API}/memberships/purchase", headers=nm, json={"plan_id": plan["id"], "household_id": None,
                                                                           "idempotency_key": f"TEST_{uuid.uuid4().hex}"}, timeout=40).json()
        assert hook("subscription.charged", p["payment"]["subscription_id"], payment_id=f"pay_TEST{uuid.uuid4().hex[:10]}").status_code == 200
        m = requests.get(f"{API}/membership", headers=nm, timeout=20).json()["membership"]
        try:
            ctx = requests.get(f"{API}/tez/context", headers=nm, timeout=20).json()
            ids = [t["id"] for t in ctx["topics"]]
            assert not {"visits", "complimentary", "history"} & set(ids), ids
            assert {"includes", "next", "renewal", "how_to_book"} <= set(ids), ids
            msgs = requests.post(f"{API}/tez/message", headers=nm, json={"topic": "how_to_book"}, timeout=20).json()["messages"]
            txt = msgs[-1]["text"]
            assert "Covered visits" not in txt and "member price" in txt.lower(), txt
        finally:
            requests.post(f"{API}/memberships/autopay/cancel", headers=nm, timeout=40)
            DB.memberships.update_one({"id": m["id"]}, {"$set": {"status": "cancelled"}})
            DB.payments_log.delete_many({"user_id": m["user_id"], "subscription_id": p["payment"]["subscription_id"]})
