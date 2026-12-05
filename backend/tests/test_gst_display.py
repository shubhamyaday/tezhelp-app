import os
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "t")
os.environ.setdefault("JWT_SECRET", "x")
import pytest
try:
    from backend.core import line, totals
    from backend.price_breakup import booking_breakup
    from backend.server import public_service
except ModuleNotFoundError:
    from core import line, totals
    from price_breakup import booking_breakup
    from server import public_service


def test_service_shows_gst_inclusive_price_but_keeps_ex_gst():
    s = public_service({"id": "a", "name": "x", "price": 1000, "gst_rate": 18, "member_price": 800})
    assert s["price"] == 1000 and s["member_price"] == 800                 # calculations still read ex-GST
    assert s["price_incl_gst"] == 1180 and s["member_price_incl_gst"] == 944


def test_line_incl_fields_and_totals_unchanged():
    l = line("Clean", 1000, 2, 18, "service", False, "a", 1200)
    assert l["amount"] == 2000 and l["gst"] == 360                          # internal ex-GST numbers untouched
    assert l["amount_incl_gst"] == 2360 and l["unit_price_incl_gst"] == 1180 and l["list_unit_price_incl_gst"] == 1416
    assert totals([l])["subtotal"] == 2000 and totals([l])["total"] == 2360


def test_breakup_rows_add_up_to_the_charge_with_gst_included():
    ls = [line("Deep clean", 1000, 2, 18, "service", False, "a", 1200), line("Add", 100, 1, 18, "addon", True, "b", 100)]
    t = totals(ls)
    b = booking_breakup(ls, t["total"])
    assert b["taxable"] == 2000 and b["gst_total"] == 360                    # internal breakup unchanged
    assert round(b["list_total_incl"] - b["discount_total_incl"], 2) == t["total"] == 2360
    assert round(sum(d["amount_incl"] for d in b["discounts"]), 2) == b["discount_total_incl"]
    assert b["gst_included"] == 360


def test_no_discount_breakup_adds_up_exactly():
    ls = [line("A", 333.33, 1, 18, "service"), line("B", 99.99, 1, 18, "addon")]
    t = totals(ls)
    b = booking_breakup(ls, t["total"])
    assert round(sum(i["amount_incl"] for i in b["items"]), 2) == t["total"]
