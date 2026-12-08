"""Invoices: fee, credit for missed days, billable repairs, GST split, numbering, payments with TDS."""
import asyncio
import os
from datetime import date, datetime

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "bill_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import b2b as B
import b2b_attendance as A
import b2b_billing as BL
import core

ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
NOW = datetime(2026, 12, 8, 18, 0, tzinfo=core.IST)         # Tuesday evening, after the shift


async def setup(gst="06ABCDE1234F1Z5", fee=10000):
    d = AsyncMongoMockClient()["bill_test"]
    for m in (core, B, A, BL):
        m.db = d
    for m in (A, BL):
        m.ist_now = lambda: NOW
        m.today_ist = lambda: date(2026, 12, 8)
    await d.settings.insert_one({"id": "global", "business_name": "TezHelp", "business_gstin": "09ASUPY0435F1Z7", "business_address": "Lucknow"})
    await d.users.insert_one({"id": "p0", "name": "Meena", "mobile": "9800000000", "role": "partner", "status": "active", "partner": {}})
    await d.b2b_clients.insert_one({"id": "c1", "name": "Acme", "status": "active", "plan": "Standard", "monthly_fee": fee, "gst_no": gst, "billing_address": "Gurgaon"})
    await d.b2b_sites.insert_one({"id": "s1", "client_id": "c1", "name": "Floor 3", "status": "active", "shift": {"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "13:00"},
                                  "staff": [{"partner_id": "p0", "role": "cleaner", "since": "2026-12-01T00:00:00"}]})
    return d


def run(c):
    return asyncio.run(c)


def test_draft_credit_gst_and_numbering():
    async def go():
        d = await setup()
        # 1-8 Dec: Dec 1,2,3,4,7,8 are working days (6 days). Verify 5 of them, miss Dec 3.
        await BL.service_days("2026-12", "c1")
        for dt in ["2026-12-01", "2026-12-02", "2026-12-04", "2026-12-07", "2026-12-08"]:
            await d.b2b_attendance.update_one({"date": dt, "partner_id": "p0"}, {"$set": {"status": "checked_out"}})
        inv = await BL.generate(BL.GenerateIn(client_id="c1", month="2026-12"), ADMIN)
        assert inv["status"] == "draft" and inv["service_days"]["days"] == 6 and inv["service_days"]["missed"] == 1
        credit = [l for l in inv["lines"] if l["kind"] == "credit"][0]
        assert credit["amount"] == -1666.67
        assert inv["subtotal"] == 8333.33 and inv["igst"] == 1500.0 and inv["cgst"] == 0          # Haryana client, UP seller: IGST
        assert inv["total"] == 9833.0 and inv["intra_state"] is False
        again = await BL.generate(BL.GenerateIn(client_id="c1", month="2026-12"), ADMIN)
        assert again["id"] == inv["id"] and await d.b2b_invoices.count_documents({}) == 1        # the draft is rebuilt, not duplicated
        w = await BL.edit_draft(inv["id"], BL.DraftPatch(waive_credit=True, extra_lines=[BL.ExtraLine(description="Deep clean", amount=500)], note="Thanks"), ADMIN)
        assert w["subtotal"] == 10500.0 and w["note"] == "Thanks" and not [l for l in w["lines"] if l["kind"] == "credit"]
        i = await BL.issue(inv["id"], ADMIN)
        assert i["number"] == "TH/26-27/0001" and i["due_date"] == "2026-12-15"
        with pytest.raises(HTTPException):
            await BL.edit_draft(inv["id"], BL.DraftPatch(note="x"), ADMIN)
        with pytest.raises(HTTPException) as e:
            await BL.generate(BL.GenerateIn(client_id="c1", month="2026-12"), ADMIN)
        assert e.value.status_code == 409
        pdf = await BL.pdf(inv["id"], ADMIN)
        assert pdf.body[:4] == b"%PDF"
    run(go())


def test_same_state_split_and_repairs_and_payments():
    async def go():
        d = await setup(gst="09ABCDE1234F1Z5")                                                     # same state as us: CGST + SGST
        await d.b2b_tickets.insert_one({"id": "t1", "ticket_no": "TK-0001", "client_id": "c1", "title": "Tap washer", "status": "closed", "billable": True, "cost": 150, "closed_at": "2026-12-05T10:00:00"})
        await d.b2b_tickets.insert_one({"id": "t2", "ticket_no": "TK-0002", "client_id": "c1", "title": "Free fix", "status": "closed", "billable": False, "cost": 90, "closed_at": "2026-12-05T10:00:00"})
        await d.b2b_tickets.insert_one({"id": "t3", "ticket_no": "TK-0003", "client_id": "c1", "title": "Old", "status": "closed", "billable": True, "cost": 70, "closed_at": "2026-11-05T10:00:00"})
        for dt in ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]:
            await BL.ensure_day(dt, client_id="c1")
            await d.b2b_attendance.update_one({"date": dt, "partner_id": "p0"}, {"$set": {"status": "present"}})
        inv = await BL.generate(BL.GenerateIn(client_id="c1", month="2026-12"), ADMIN)
        reps = [l for l in inv["lines"] if l["kind"] == "repair"]
        assert len(reps) == 1 and reps[0]["amount"] == 150
        assert inv["subtotal"] == 10150.0 and inv["cgst"] == 913.5 and inv["sgst"] == 913.5 and inv["total"] == 11977.0 and inv["round_off"] == 0.0
        with pytest.raises(HTTPException):
            await BL.pay(inv["id"], BL.PayIn(amount=100), ADMIN)                                      # not issued yet
        await BL.issue(inv["id"], ADMIN)
        assert (await d.b2b_tickets.find_one({"id": "t1"}))["invoice_id"] == inv["id"]
        p = await BL.pay(inv["id"], BL.PayIn(amount=5000, method="upi", reference="U1"), ADMIN)
        assert p["status"] == "issued" and p["balance"] == 6977.0
        with pytest.raises(HTTPException):
            await BL.pay(inv["id"], BL.PayIn(amount=9000), ADMIN)
        p = await BL.pay(inv["id"], BL.PayIn(amount=6000, tds=977), ADMIN)                           # money plus tax deducted at source
        assert p["status"] == "paid" and p["balance"] == 0 and len(p["payments"]) == 2
        with pytest.raises(HTTPException):
            await BL.void(inv["id"], BL.VoidIn(reason="mistake"), ADMIN)
        lst = await BL.list_invoices("2026-12", None, None, ADMIN)
        assert lst["totals"]["billed"] == 11977.0 and lst["totals"]["outstanding"] == 0
    run(go())


def test_void_releases_repairs_and_validations():
    async def go():
        d = await setup(fee=0)
        with pytest.raises(HTTPException) as e:
            await BL.generate(BL.GenerateIn(client_id="c1", month="2026-12"), ADMIN)
        assert e.value.status_code == 400
        with pytest.raises(HTTPException):
            await BL.generate(BL.GenerateIn(client_id="c1", month="2027-01"), ADMIN)
        with pytest.raises(HTTPException):
            await BL.generate(BL.GenerateIn(client_id="nope", month="2026-12"), ADMIN)
        await d.b2b_tickets.insert_one({"id": "t1", "ticket_no": "TK-0001", "client_id": "c1", "title": "Pipe", "status": "closed", "billable": True, "cost": 400, "closed_at": "2026-12-03T10:00:00"})
        inv = await BL.generate(BL.GenerateIn(client_id="c1", month="2026-12"), ADMIN)
        await BL.issue(inv["id"], ADMIN)
        v = await BL.void(inv["id"], BL.VoidIn(reason="wrong client"), ADMIN)
        assert v["status"] == "void" and "invoice_id" not in await d.b2b_tickets.find_one({"id": "t1"})
        again = await BL.generate(BL.GenerateIn(client_id="c1", month="2026-12"), ADMIN)             # a new draft can follow a void
        assert again["id"] != inv["id"] and again["status"] == "draft"
    run(go())


def test_business_details():
    async def go():
        d = await setup()
        with pytest.raises(Exception):
            BL.BusinessIn(business_name="TezHelp", business_gstin="12345")
        out = await BL.set_business(BL.BusinessIn(business_name="TezHelp", business_gstin=" 06abcde1234f1z5 ", business_address="Gurgaon"), ADMIN)
        assert out["business_gstin"] == "06ABCDE1234F1Z5"
        assert (await BL.get_business(ADMIN))["business_address"] == "Gurgaon"
    run(go())
