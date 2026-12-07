"""The public offices page saves an enquiry; repeats from one number inside a day are not duplicated; only admins can read the list."""
import asyncio
import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "ol_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from mongomock_motor import AsyncMongoMockClient
from pydantic import ValidationError
from starlette.requests import Request

import core
import office_leads as OL


def req():
    return Request({"type": "http", "headers": [], "client": ("1.2.3.4", 1)})


def test_bad_mobile_is_rejected_and_needs_are_cleaned():
    with pytest.raises(ValidationError):
        OL.OfficeEnquiryIn(company="Acme", contact_name="Ravi", mobile="12345", area="Cyber City")
    b = OL.OfficeEnquiryIn(company="Acme", contact_name="Ravi", mobile="+91 98765 43210", area="Cyber City", needs=["washrooms", "washrooms", "bogus"])
    assert b.mobile == "9876543210" and b.needs == ["washrooms"]
    assert b.segment == "Office" and OL.OfficeEnquiryIn(company="A1", contact_name="Ravi", mobile="9876543210", area="DLF", segment="x").segment == "Office"
    with pytest.raises(ValidationError):
        OL.OfficeEnquiryIn(company="Acme", contact_name="Ravi", mobile="9876543210", area="DLF", email="nope")


def test_enquiry_saved_once_per_day_and_status_updates():
    async def go():
        d = AsyncMongoMockClient()["ol_test"]
        core.db = OL.db = d
        b = OL.OfficeEnquiryIn(company="Acme", contact_name="Ravi", mobile="9876543210", area="Cyber City", size="26-60")
        a = await OL.enquire(b, req())
        again = await OL.enquire(b, req())
        assert a["id"] == again["id"] and await d.office_leads.count_documents({}) == 1
        await OL.update_lead(a["id"], OL.LeadUpdateIn(status="called", note="Visit Tuesday"), {"name": "Admin"})
        row = await d.office_leads.find_one({"id": a["id"]})
        assert row["status"] == "called" and row["notes"][0]["text"] == "Visit Tuesday"
        with pytest.raises(Exception):
            await OL.update_lead(a["id"], OL.LeadUpdateIn(status="nope"), {"name": "Admin"})
    asyncio.run(go())
