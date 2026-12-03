"""Partner types (human / vendor) and the vendor quote flow."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import core
import partners as PT
import vendors as VD

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "adm", "name": "Ops", "role": "admin"}
ALL = {k: True for k in PT.VENDOR_CHECKS}


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    for m in (core, PT, VD):
        m.db = d
    await d.users.insert_one({"id": "adm", "name": "Ops", "role": "admin", "status": "active", "mobile": "+919999999999"})
    await d.users.insert_one({"id": "cust", "name": "Aarav", "role": "customer", "status": "active", "mobile": "+919800000001"})
    await d.households.insert_one({"id": "h1", "user_id": "cust", "flat": "4B", "society": "Green Residency", "locality": "Vasant Vihar", "city": "Gurugram", "pincode": "122001", "access_instructions": "Guard has key"})
    await d.te_requests.insert_one({"_id": "TZR1", "customer_id": "cust", "home_id": "h1", "category": "appliance_repair", "description": "AC not cooling in bedroom",
                                    "status": "sourcing", "urgency": "normal", "approval": None, "provider": None})
    return d


def vend(mobile="9811111111", name="Cool Air Services", **kw):
    v = PT.VendorIn(business_name=name, contact_person="Raj", checks=kw.pop("checks", ALL), verified=kw.pop("verified", True), **kw)
    return PT.PartnerIn(name="Raj Kumar", mobile=mobile, pin="1234", type="vendor", categories=["Appliance Repair", "AC"], vendor=v)


async def make_vendor(db, **kw):
    c = await PT.create_partner(vend(**kw), ADMIN)
    return await db.users.find_one({"id": c["id"]})


async def test_vendor_creation_and_verification_rules(db):
    u = await make_vendor(db)
    assert u["partner"]["type"] == "vendor" and u["partner"]["categories"] == ["ac", "appliance_repair"]
    assert u["partner"]["vendor"]["verification"]["status"] == "verified"
    with pytest.raises(HTTPException) as e:   # can't verify with checks missing
        await PT.create_partner(vend("9822222222", checks={"identity": True}), ADMIN)
    assert e.value.status_code == 400
    with pytest.raises(HTTPException):          # business name required
        await PT.create_partner(PT.PartnerIn(name="Raj", mobile="9833333333", pin="1234", type="vendor", vendor=PT.VendorIn()), ADMIN)


async def test_type_cannot_change_and_list_filters(db):
    v = await make_vendor(db)
    h = await PT.create_partner(PT.PartnerIn(name="Ravi Kumar", mobile="9844444444", pin="1234", categories=["Bathroom"], engagement="part_time", pay_per_job=300), ADMIN)
    assert h["type"] == "human" and h["engagement"] == "part_time"
    assert [p["id"] for p in await PT.list_partners(type="vendor", admin=ADMIN)] == [v["id"]]
    assert [p["id"] for p in await PT.list_partners(type="human", admin=ADMIN)] == [h["id"]]
    with pytest.raises(HTTPException):
        await PT.update_partner(v["id"], PT.PartnerIn(name="Raj Kumar", mobile="9811111111", type="human"), ADMIN)


async def test_vendors_never_get_booking_jobs_or_capacity(db):
    await make_vendor(db)
    await PT.create_partner(PT.PartnerIn(name="Ravi", mobile="9844444444", pin="1234", categories=["appliance_repair"], salary_monthly=30000), ADMIN)
    pool = await core.category_partners("appliance_repair")
    assert [p["name"] for p in pool] == ["Ravi"]


async def test_full_quote_flow_with_redaction(db):
    v = await make_vendor(db)
    other = await make_vendor(db, mobile="9855555555", name="Chill Fix")
    # lead goes only to chosen, verified vendors
    assert (await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"], other["id"]]), ADMIN))["sent"] == 2
    assert (await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"]]), ADMIN))["sent"] == 0   # no duplicates
    mine = await VD.my_leads(v)
    lead = mine["leads"][0]
    assert lead["area"] == "Vasant Vihar, Gurugram" and "job" not in lead
    assert "4B" not in str(lead) and "919800000001" not in str(lead)     # no address / phone before award
    q = await VD.send_quote(lead["id"], VD.QuoteIn(amount_inr=2000, note="Gas top-up and service"), v)
    assert q["status"] == "quoted"
    await VD.send_quote((await VD.my_leads(other))["leads"][0]["id"], VD.QuoteIn(amount_inr=2400, note="Full service"), other)
    out = await VD.award(lead["id"], ADMIN)
    assert out["suggested_price_inr"] == 2300 and out["provider_name"] == "Cool Air Services"   # 2000 + 15%
    assert (await db.te_requests.find_one({"_id": "TZR1"}))["provider"]["id"] == v["id"]
    won = await VD.my_lead(lead["id"], v)
    assert won["job"]["address"].startswith("4B, Green Residency") and won["job"]["customer_mobile"] == "+919800000001"
    lost = (await VD.my_leads(other))["leads"][0]
    assert lost["status"] == "lost" and "job" not in lost
    with pytest.raises(HTTPException):   # second award refused
        await VD.award(lost["id"], ADMIN)
    with pytest.raises(HTTPException):   # can't finish before starting with the customer's code
        await VD.post_update(lead["id"], VD.UpdateIn(text="Work finished", done=True), v)
    await VD.start_job(lead["id"], VD.StartIn(otp=VD.otp_code(lead["id"], 1)), v)
    done = await VD.post_update(lead["id"], VD.UpdateIn(text="Work finished", done=True), v)
    assert done["status"] == "work_done"


async def test_guards(db):
    v = await make_vendor(db)
    pending = await make_vendor(db, mobile="9866666666", name="Pending Co", verified=False, checks={})
    with pytest.raises(HTTPException) as e:
        await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[pending["id"]]), ADMIN)
    assert "verified" in e.value.detail
    await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"]]), ADMIN)
    lid = (await VD.my_leads(v))["leads"][0]["id"]
    with pytest.raises(HTTPException):   # can't award without a quote
        await VD.award(lid, ADMIN)
    with pytest.raises(HTTPException):   # nor post updates before being awarded
        await VD.post_update(lid, VD.UpdateIn(text="hello"), v)
    # another vendor can't touch this lead
    other = await make_vendor(db, mobile="9877777777", name="Other")
    with pytest.raises(HTTPException) as e:
        await VD.send_quote(lid, VD.QuoteIn(amount_inr=100, note="steal it"), other)
    assert e.value.status_code == 404
    # closed requests stop taking quotes
    await db.te_requests.update_one({"_id": "TZR1"}, {"$set": {"status": "cancelled"}})
    with pytest.raises(HTTPException):
        await VD.send_quote(lid, VD.QuoteIn(amount_inr=100, note="too late"), v)
    # human partners can't use vendor endpoints
    with pytest.raises(HTTPException) as e:
        await VD.vendor_only({"id": "h", "role": "partner", "partner": {"type": "human"}})
    assert e.value.status_code == 403


# ---------------------------------------------------------------- customer side: compare, pay, OTP, feedback, re-do
CUST = {"id": "cust", "name": "Aarav", "role": "customer"}
STRANGER = {"id": "other", "name": "Someone", "role": "customer"}


async def quoted(db, mobile, name, amount, **kw):
    v = await make_vendor(db, mobile=mobile, name=name)
    await VD.send_leads("TZR1", VD.SendLeadsIn(vendor_ids=[v["id"]]), ADMIN) if not await db.vendor_leads.find_one({"request_id": "TZR1", "vendor_id": v["id"]}) else None
    lid = (await db.vendor_leads.find_one({"request_id": "TZR1", "vendor_id": v["id"]}))["id"]
    await VD.send_quote(lid, VD.QuoteIn(amount_inr=amount, note="Service and parts", excluded="New compressor", **kw), v)
    return v, lid


def order_for(lid, db_quote, user="cust", amount=None, oid="ord1"):
    return {"id": oid, "user_id": user, "amount": amount or VD.customer_price(db_quote["amount_inr"], 15), "intent": {"lead_id": lid, "quote": db_quote}}


async def book(db, lid):
    lead = await db.vendor_leads.find_one({"id": lid})
    out = await VD.apply_quote_order(order_for(lid, lead["quote"]))
    assert out["status"] == "won"
    return await db.vendor_leads.find_one({"id": lid})


async def test_customer_compares_quotes_with_stats_and_recommendation(db):
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    b, lb = await quoted(db, "9822222222", "Chill Fix", 2600)
    # Cool Air has history: 4 finished jobs, rated 5
    for i in range(4):
        await db.vendor_leads.insert_one({"id": f"old{i}", "request_id": "OLD", "vendor_id": a["id"], "status": "confirmed", "done_at": "2026-10-01T10:00:00Z", "feedback": {"rating": 5}})
    out = await VD.my_quotes("TZR1", CUST)
    cards = {c["vendor_name"]: c for c in out["quotes"]}
    assert cards["Cool Air"]["price_inr"] == 2300 and cards["Chill Fix"]["price_inr"] == 2990      # vendor price + 15%
    assert cards["Cool Air"]["stats"] == {"rating": 5.0, "reviews": 4, "completion_rate": 100, "jobs_done": 4, "redo_rate": 0}
    assert cards["Chill Fix"]["stats"]["rating"] is None and cards["Chill Fix"]["redo_hours"] == 24
    assert cards["Cool Air"]["scope_included"] == "Service and parts" and cards["Cool Air"]["scope_excluded"] == "New compressor"
    assert out["recommended"] == la and "lowest price" in out["reasons"]
    assert "Recommended" in cards["Cool Air"]["tags"] and "Lowest price" in cards["Cool Air"]["tags"]
    with pytest.raises(HTTPException) as e:      # someone else's request
        await VD.my_quotes("TZR1", STRANGER)
    assert e.value.status_code == 404


async def test_expired_quote_cannot_be_paid(db):
    v, lid = await quoted(db, "9811111111", "Cool Air", 2000)
    await db.vendor_leads.update_one({"id": lid}, {"$set": {"quote.valid_until": "2020-01-01T00:00:00Z"}})
    assert (await VD.my_quotes("TZR1", CUST))["quotes"][0]["expired"] is True
    with pytest.raises(HTTPException) as e:
        await VD.pay_quote(lid, CUST)
    assert e.value.status_code == 410


async def test_payment_books_the_job_once_and_flags_a_second_payment(db):
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    b, lb = await quoted(db, "9822222222", "Chill Fix", 2600)
    lead = await book(db, la)
    assert lead["booking_code"].startswith("VS") and lead["payment"]["amount"] == 2300
    assert (await db.vendor_leads.find_one({"id": lb}))["status"] == "lost"
    r = await db.te_requests.find_one({"_id": "TZR1"})
    assert r["status"] == "confirmed" and r["approval"]["lead_id"] == la and r["provider"]["id"] == a["id"]
    again = await VD.apply_quote_order(order_for(la, lead["quote"]))          # same order again changes nothing
    assert again["status"] == "won" and (await db.vendor_leads.count_documents({"status": "won"})) == 1
    late = await VD.apply_quote_order(order_for(lb, (await db.vendor_leads.find_one({"id": lb}))["quote"], oid="ord2"))
    assert late["status"] == "refund_needed"                                   # never a second job
    assert (await db.vendor_leads.find_one({"id": lb}))["status"] == "lost"
    kinds = [e["kind"] for e in await db.case_events.find({"request_id": "TZR1"}).to_list(50)]
    assert "booked" in kinds and "refund_needed" in kinds
    with pytest.raises(HTTPException):                                         # can't pay another quote once booked
        await VD.pay_quote(lb, CUST)


async def test_otp_flow(db):
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    await book(db, la)
    job = (await VD.my_quotes("TZR1", CUST))["job"]
    code = job["otp"]
    assert code and len(code) == 6 and code == VD.otp_code(la, 1)
    stored = await db.vendor_leads.find_one({"id": la})
    assert code not in str(stored)                                             # the code itself is never stored
    wrong = "000000" if code != "000000" else "111111"
    for i in range(5):                                                          # five wrong tries lock it
        with pytest.raises(HTTPException) as e:
            await VD.start_job(la, VD.StartIn(otp=wrong), a)
        assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        await VD.start_job(la, VD.StartIn(otp=code), a)                        # even the right code is refused now
    assert e.value.status_code == 423
    assert (await VD.my_quotes("TZR1", CUST))["job"]["otp"] is None
    new = (await VD.regenerate_otp(la, CUST))["otp"]                          # customer makes a new one
    assert new != code and new == VD.otp_code(la, 2)
    with pytest.raises(HTTPException):
        await VD.start_job(la, VD.StartIn(otp=code), a)                        # the old code is dead
    out = await VD.start_job(la, VD.StartIn(otp=new), a)
    assert out["status"] == "started"
    with pytest.raises(HTTPException) as e:                                    # single use
        await VD.start_job(la, VD.StartIn(otp=new), a)
    assert e.value.status_code == 400
    assert (await db.te_requests.find_one({"_id": "TZR1"}))["status"] == "in_progress"


async def test_expired_otp_and_other_vendor_cannot_start(db):
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    b = await make_vendor(db, mobile="9899999999", name="Other Co")
    await book(db, la)
    code = VD.otp_code(la, 1)
    with pytest.raises(HTTPException) as e:
        await VD.start_job(la, VD.StartIn(otp=code), b)
    assert e.value.status_code == 404
    await db.vendor_leads.update_one({"id": la}, {"$set": {"otp.expires_at": "2020-01-01T00:00:00Z"}})
    with pytest.raises(HTTPException) as e:
        await VD.start_job(la, VD.StartIn(otp=code), a)
    assert e.value.status_code == 410


async def test_admin_override_start_is_logged(db):
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    await book(db, la)
    await VD.force_start(la, VD.ForceStartIn(reason="Customer unreachable, owner confirmed by phone"), ADMIN)
    ev = [e for e in await db.case_events.find({"kind": "started"}).to_list(5)]
    assert "admin override" in ev[0]["summary"] and "unreachable" in ev[0]["summary"]


async def test_done_confirm_feedback_and_redo_window(db):
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    await book(db, la)
    await VD.start_job(la, VD.StartIn(otp=VD.otp_code(la, 1)), a)
    with pytest.raises(HTTPException):                                         # nothing to rate or redo yet
        await VD.give_feedback(la, VD.FeedbackIn(rating=5), CUST)
    await VD.post_update(la, VD.UpdateIn(text="All done, gas refilled", done=True), a)
    j = await VD.my_quotes("TZR1", CUST)
    assert j["job"]["can_redo"] and j["job"]["can_confirm"] and j["job"]["can_feedback"]
    fb = await VD.give_feedback(la, VD.FeedbackIn(rating=4, tags=["punctual", "bogus"], comment="Good"), CUST)
    assert fb["feedback"]["rating"] == 4 and fb["feedback"]["tags"] == ["punctual"]
    with pytest.raises(HTTPException):                                         # feedback only once
        await VD.give_feedback(la, VD.FeedbackIn(rating=1), CUST)
    with pytest.raises(HTTPException):                                         # someone else can't touch the job
        await VD.give_feedback(la, VD.FeedbackIn(rating=1), STRANGER)
    assert (await VD.vendor_stats(a["id"]))["rating"] == 4.0
    with pytest.raises(HTTPException) as e:                                    # Tez has to look at it first
        await VD.request_redo(la, VD.RedoIn(reason="Still not cooling in the corner"), CUST)
    assert e.value.status_code == 409
    await db.vendor_leads.update_one({"id": la}, {"$set": {"warranty": {"status": "triage", "issue_label": "Not cooling"}}})
    r = await VD.request_redo(la, VD.RedoIn(reason="Still not cooling in the corner"), CUST)
    assert r["status"] == "redo_requested"
    lead_view = await VD.my_lead(la, a)
    assert lead_view["job"]["redo_reason"].startswith("Still not cooling")
    await VD.post_update(la, VD.UpdateIn(text="Re-checked and fixed the vent", done=True), a)
    assert (await db.vendor_leads.find_one({"id": la}))["status"] == "work_done"
    assert (await VD.vendor_stats(a["id"]))["redo_rate"] == 100
    # after 24 hours the window is closed
    await db.vendor_leads.update_one({"id": la}, {"$set": {"done_at": "2026-01-01T00:00:00Z", "warranty": {"status": "triage"}}})
    with pytest.raises(HTTPException) as e:
        await VD.request_redo(la, VD.RedoIn(reason="Too late to ask now"), CUST)
    assert e.value.status_code == 410
    assert (await VD.my_quotes("TZR1", CUST))["job"]["can_redo"] is False


async def test_admin_trail_and_case_list(db):
    a, la = await quoted(db, "9811111111", "Cool Air", 2000)
    await book(db, la)
    out = await VD.cases(ADMIN)
    row = out[0]
    assert row["request_id"] == "TZR1" and row["stage"] == "won" and row["vendor"] == "Cool Air"
    d = await VD.case_detail("TZR1", ADMIN)
    kinds = [e["kind"] for e in d["events"]]
    assert kinds[0] == "rfq_sent" and "quote" in kinds and "booked" in kinds
    assert all("otp" not in l or l["otp"] is None for l in d["leads"]) and "otp_state" in d["leads"][0]
    assert str(VD.otp_code(la, 1)) not in str(d)                               # admin never sees the code
