"""Customer contact is visible to the person on the job only while it is live; after completion only the name stays. Completed jobs show a GST breakup."""
import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from contact import booking_breakup, customer_block, map_url, vendor_breakup
import partners as P

HOME = {"flat": "B-12", "society": "Palm Court", "locality": "Sector 66", "city": "Gurugram", "pincode": "122018", "access_instructions": "Gate 2"}


def test_live_job_shows_contact_and_navigation_link():
    b = customer_block("Asha", "9876543210", HOME, False)
    assert b["customer_mobile"] == "9876543210" and "Palm Court" in b["address"] and b["map_url"].startswith("https://www.google.com/maps/dir/?api=1&destination=")
    assert "Palm%20Court" in b["map_url"] and b["contact_hidden"] is False


def test_completed_job_keeps_only_the_name():
    b = customer_block("Asha", "9876543210", HOME, True)
    assert b == {"customer_name": "Asha", "customer_mobile": "", "address": "", "access_instructions": "", "preferences": "", "map_url": "", "contact_hidden": True}


def test_partner_job_view_strips_contact_and_adds_breakup_when_completed():
    lines = [{"kind": "service", "name": "Bathroom clean", "qty": 1, "amount": 500, "gst_rate": 18, "gst": 90, "covered": False},
             {"kind": "platform_fee", "name": "Platform fee", "qty": 1, "amount": 49, "gst_rate": 18, "gst": 8.82, "covered": False}]
    b = {"id": "b1", "code": "TZ1", "service_name": "Bathroom clean", "date": "2026-12-03", "slot": "10:00", "status": "confirmed", "customer_name": "Asha", "customer_mobile": "9876543210",
         "household_snapshot": HOME, "lines": lines, "assigned_to": "p1"}
    live = P.job_view(b)
    assert live["customer_mobile"] == "9876543210" and live["map_url"] and "breakup" not in live
    done = P.job_view({**b, "status": "completed"})
    assert done["customer_mobile"] == "" and done["address"] == "" and done["customer_name"] == "Asha"
    assert done["breakup"] == {"lines": [{"name": "Bathroom clean", "qty": 1, "amount": 500, "gst_rate": 18, "gst": 90, "covered": False}], "subtotal": 500.0, "gst": 90.0, "total": 590.0}


def test_vendor_breakup_shows_gst_included_and_no_margin():
    v = vendor_breakup(1000, [{"title": "New tap", "amount_inr": 200}])
    assert v["total"] == 1200 and v["gst_included"] == 183.05 and v["excl_gst"] == 1016.95 and [x["name"] for x in v["lines"]] == ["Original job", "New tap"]
