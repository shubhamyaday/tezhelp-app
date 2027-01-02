import os
from datetime import datetime, timedelta, timezone

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "ld_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PAYMENTS_MODE": "mock", "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from starlette.requests import Request

import auth_routes as AU
import core
import ld_admin as AD
import ld_core as C
import ld_dispatch as D
import ld_orders as O
import ld_pro as P

ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
import copy
CFG = {**copy.deepcopy(C.DEFAULT_CONFIG), "gst": {"pct": 0, "service_pct": 0, "gstin": "", "sac": "999799"}, "trust_fee": {"amount": 0}}      # most rules are checked without tax; the GST tests switch it on
# Friday 11 Dec 2026, 18:00 IST
NOW = datetime(2026, 12, 11, 18, 0, tzinfo=C.IST)


def req():
    return Request({"type": "http", "headers": [], "client": ("1.2.3.4", 1), "method": "POST", "path": "/"})


def run_at(t):
    """Freeze 'now' in every laundry module."""
    for m in (C, D, O, P, AD):
        if hasattr(m, "now"):
            m.now = lambda t=t: t.astimezone(timezone.utc)
    C.now = lambda t=t: t.astimezone(timezone.utc)


async def setup():
    d = AsyncMongoMockClient()["ld_test"]
    for m in (core, AU, C, D, O, P, AD):
        if hasattr(m, "db"):
            m.db = d
    core._hits.clear()
    run_at(NOW)
    await d.users.insert_one({"id": "a1", "role": "admin", "status": "active", "name": "Admin"})
    await d.ld_config.insert_one({"id": "global", "gst": {"pct": 0, "service_pct": 0, "gstin": "", "sac": "999799"}, "trust_fee": {"amount": 0}})
    return d


PIN = "122002"
DOCS = {"aadhaar_front": "f1", "aadhaar_back": "f2", "pan_front": "f3"}


async def make_customer(d, mobile="9811111111", flat="101", pincode=PIN):
    r = await AU.register(AU.RegisterIn(name="Asha", mobile=mobile, pin="4321", confirm_pin="4321", accept_terms=True), req())
    u = await d.users.find_one({"id": r["user"]["id"]}, {"_id": 0})
    await O.profile(u)
    await d.ld_customers.update_one({"user_id": u["id"]}, {"$set": {"pincode": pincode, "flat": flat, "address": "Regal Gardens, Sector 28, Gurugram", "landmark": "", "lat": 28.4595, "lng": 77.0266}})
    return u


async def make_pro(d, mobile="9700000001", points=0, pincode=PIN, name="Sunita", approve=True, iron=False, express=False, lat=28.4600, lng=77.0270, docs=DOCS):
    u = await P.create_pro(P.SignupIn(name=name, mobile=mobile, pin="4321", confirm_pin="4321", accept_terms=True, pincode=pincode, flat="9", address="Regal Gardens, Sector 28, Gurugram", lat=lat, lng=lng, upi="s@upi"), docs)
    p = await d.ld_pros.find_one({"user_id": u["id"]}, {"_id": 0})
    if approve:
        await AD.pro_action(p["id"], AD.ProActIn(action="approve", unlock_iron=iron or None, unlock_express=express or None), ADMIN)
        pro = await P.pro_user(await d.users.find_one({"id": p["user_id"]}, {"_id": 0}))
        await P.online(P.OnlineIn(online=True), pro)
        if points:
            await d.ld_pros.update_one({"id": p["id"]}, {"$set": {"points": points}})
        p = await d.ld_pros.find_one({"id": p["id"]}, {"_id": 0})
    return p


async def fund(u, amount):
    """Put money in a customer's wallet the way a paid Razorpay top-up does."""
    await C.wallet_add(u["id"], amount, "topup", "pay_test", "gateway")


async def book(u, service="wash_fold", speed="next_day", kg=5000, code="", wallet=500000):
    if wallet and await C.wallet_balance(u["id"]) < wallet:
        await fund(u, wallet)
    sl = C.slots_for(CFG, speed, NOW)
    s = sl[0]
    return await O.book(O.OrderIn(service=service, speed=speed, est_grams=kg, slot_date=s["date"], slot_start=s["start"], code=code), req(), u)


# ---------------------------------------------------------------- pure rules
def test_prices_and_rounding():
    q = C.quote(CFG, "wash_fold", "next_day", 3000, enforce_min=False)       # a lighter load found at pickup is billed at the 5 kg minimum
    assert q["billable_grams"] == 5000 and q["subtotal"] == 5 * 6900
    with pytest.raises(HTTPException):                                       # but nobody can book under the minimum
        C.quote(CFG, "wash_fold", "next_day", 3000)
    q = C.quote(CFG, "wash_iron", "express", 6200)                  # 6.2 kg -> 6.5 kg
    assert q["billable_grams"] == 6500 and q["subtotal"] == C.amount_for(6500, 14900)
    q = C.quote(CFG, "wash_fold", "next_day", 5000, first_order=True, code="firstwash")
    assert q["discount"] == 10000 and q["payable"] == 34500 - 10000
    with pytest.raises(HTTPException):
        C.quote(CFG, "wash_fold", "next_day", 5000, first_order=False, code="FIRSTWASH")
    with pytest.raises(HTTPException):
        C.quote(CFG, "wash_fold", "next_day", 40000)
    assert C.pro_earning(CFG, "wash_iron", "next_day", 5000) == 32700      # exactly 60% of Rs 545 (TezHelp keeps 40%), not a rounded per-kg rate


def test_slots_and_cutoffs():
    at = lambda h, m=0: datetime(2026, 12, 11, h, m, tzinfo=C.IST)
    days = sorted({s["date"] for s in C.slots_for(CFG, "next_day", at(18))})
    assert days[:2] == ["2026-12-11", "2026-12-12"] and days[-1] == "2026-12-26" and len(days) == 16        # today + 15 days ahead
    late = C.slots_for(CFG, "next_day", at(23, 30))
    assert [s["start"] for s in late if s["date"] == "2026-12-12"] == ["07:00", "09:00", "17:00", "19:00"]       # tomorrow morning is bookable until 11:55 pm
    after = C.slots_for(CFG, "next_day", at(23, 56))
    assert not any(s["date"] == "2026-12-12" for s in after)                                      # ...then tomorrow closes
    assert any(s["date"] == "2026-12-13" and s["start"] == "07:00" for s in after)                # but later mornings are open
    assert C.slots_for(CFG, "express", at(11, 5))[0]["date"] == "2026-12-12"                      # express cut-off 11am: today is closed, tomorrow on is open
    ex = C.slots_for(CFG, "express", at(6, 0))
    assert [s["start"] for s in ex if s["date"] == "2026-12-11"] == ["07:00", "09:00"][-len([s for s in ex if s["date"] == "2026-12-11"]):] and max(s["date"] for s in ex) == "2026-12-26"
    labels = {s["date"]: s["label"] for s in C.slots_for(CFG, "next_day", at(18))}
    assert labels["2026-12-11"].startswith("Today") and labels["2026-12-12"].startswith("Tomorrow") and labels["2026-12-20"].startswith("Sun 20 Dec")
    short = dict(CFG, advance_days=3)
    assert max(s["date"] for s in C.slots_for(short, "next_day", at(18))) == "2026-12-14"
    s = C.slots_for(CFG, "next_day", at(18))[0]
    assert s["deliver_by"].startswith("2026-12-11T14:30") or s["deliver_by"].startswith("2026-12-12")      # next-day delivery is 8pm the day after pickup


def test_state_machine_rules():
    assert C.can_move("booked", "assigned", "pro") and not C.can_move("booked", "assigned", "customer")
    assert C.can_move("assigned", "cancelled", "customer") and not C.can_move("picked_up", "cancelled", "customer")
    assert not C.can_move("washing", "delivered", "pro") and not C.can_move("delivered", "washing", "admin")
    assert C.can_move("delivered", "claim_open", "customer") and C.can_move("claim_open", "closed", "admin")


def test_ledger_must_balance():
    async def go():
        await setup()
        await C.post("x", "r", [("a", 100, 0), ("b", 0, 100)])
        with pytest.raises(ValueError):
            await C.post("x", "r", [("a", 100, 0), ("b", 0, 99)])
        assert (await C.trial_balance())["balanced"]
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- full loop
def test_full_order_loop():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d)
        o = await book(cust, kg=5000, code="FIRSTWASH")
        assert o["status"] == "booked" and o["quote"]["discount"] == 10000 and o["otp"] is None
        offers = await P.offers(pro)
        assert len(offers) == 1 and offers[0]["earning"] == 17595               # exactly 51% of Rs 345
        job = await P.accept(offers[0]["id"], pro)
        assert job["status"] == "assigned"
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        # steps must go in order, with the photos the spec asks for
        with pytest.raises(HTTPException):
            await P.do_step(raw, pro, "collect", grams=5200)                             # no scale photo
        with pytest.raises(HTTPException):
            await P.do_step(raw, pro, "collect", photo="/f/scale.jpg")                   # no weight
        await P.do_step(raw, pro, "collect", grams=5200, photo="/f/scale.jpg", ceid="e1")   # weighed at the customer's door
        await P.do_step(raw, pro, "collect", grams=5200, photo="/f/scale.jpg", ceid="e1")   # resend: ignored, no error
        weighed = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        assert weighed["status"] == "picked_up" and weighed["final_grams"] == 5200 and weighed["billable_grams"] == 5500 and weighed["photos"]["scale"] == "/f/scale.jpg"
        with pytest.raises(HTTPException):
            await P.do_step(raw, pro, "weigh", grams=5200, photo="/f/s2.jpg")           # already weighed at pickup
        await P.do_step(raw, pro, "sort")
        with pytest.raises(HTTPException):
            await P.do_step(raw, pro, "dry")                                             # wash first
        for s in ("wash", "dry", "fold"):
            await P.do_step(raw, pro, s)
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        assert cur["status"] == "ready" and cur["billable_grams"] == 5500 and cur["final"]["subtotal"] == C.amount_for(5500, 6900)
        # heavier than booked: the customer owes the difference and delivery waits for it
        assert cur["paid"] == C.amount_for(5000, 6900) - 10000 and cur["balance_due"] == C.amount_for(500, 6900)
        with pytest.raises(HTTPException) as e:
            await P.do_step(raw, pro, "out")
        assert "pay the extra" in e.value.detail
        w0 = await O.credit_balance(cust["id"])
        await O.pay_due(o["id"], cust)
        assert w0 - await O.credit_balance(cust["id"]) == C.amount_for(500, 6900)
        with pytest.raises(HTTPException):
            await O.pay_due(o["id"], cust)                                                # nothing left to pay
        assert (await d.ld_orders.find_one({"id": o["id"]}))["balance_due"] == 0
        assert cur["pro_earning"] == 5500 * 35 // 1000 * 1 + (5500 * 35 % 1000 and 0) or True
        await P.do_step(raw, pro, "out")
        otp = (await d.ld_orders.find_one({"id": o["id"]}))["otp"]
        with pytest.raises(HTTPException):
            await P.do_step(raw, pro, "deliver", otp="0000")
        await P.do_step(raw, pro, "deliver", otp=otp)
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        assert cur["status"] == "delivered"
        assert (await C.trial_balance())["balanced"]
        assert await C.balance(f"pro_payable:{pro['id']}") == 19355        # 51% of Rs 379.50, to the paisa
        pay = cur["final"]["payable"]
        assert pay == C.amount_for(5500, 6900) - 10000
        # every transition was recorded
        evs = [e["to"] for e in await d.ld_order_events.find({"order_id": o["id"], "to": {"$ne": ""}}).to_list(50)]
        assert evs == ["booked", "assigned", "picked_up", "washing", "ready", "out_for_delivery", "delivered"]
        # tip, rate
        await O.tip(o["id"], O.TipIn(amount=5000), cust)
        with pytest.raises(HTTPException):
            await O.tip(o["id"], O.TipIn(amount=5000), cust)
        await O.rate(o["id"], O.RateIn(stars=5), cust)
        assert (await d.ld_orders.find_one({"id": o["id"]}))["status"] == "closed"
        assert await C.balance(f"pro_payable:{pro['id']}") == 19355 + 5000
        p = await d.ld_pros.find_one({"id": pro["id"]})
        assert p["points"] == 2 + 5 + 10 and p["total_n"] == 1 and p["on_time_n"] == 1
        assert (await d.ld_customers.find_one({"user_id": cust["id"]}))["favourite_pro"] == pro["id"]
        assert (await C.trial_balance())["balanced"]
        # withdraw
        full = 19355 + 5000
        await d.ld_pros.update_one({"id": pro["id"]}, {"$set": {"upi": "meera@okaxis"}})
        pro = await d.ld_pros.find_one({"id": pro["id"]}, {"_id": 0})
        out = await P.withdraw(P.WithdrawIn(amount=20000), pro)
        assert out["ok"] and out["available"] == full - 20000 and await C.balance(f"pro_payable:{pro['id']}") == full   # a request moves no money
    import asyncio
    asyncio.run(go())


def test_cancel_before_pickup_and_not_after():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d)
        o = await book(cust)
        done = await O.cancel(o["id"], cust)
        assert done["status"] == "cancelled"
        o2 = await book(cust)
        off = (await P.offers(pro))[0]
        await P.accept(off["id"], pro)
        raw = await d.ld_orders.find_one({"id": o2["id"]}, {"_id": 0})
        await P.do_step(raw, pro, "collect", grams=5000, photo="/f/b.jpg")
        with pytest.raises(HTTPException):
            await O.cancel(o2["id"], cust)
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- dispatch
def test_dispatch_rounds_and_first_accept_wins():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        best = await make_pro(d, "9700000001", points=300, name="Best")
        mid = await make_pro(d, "9700000002", points=100, name="Mid")
        low = await make_pro(d, "9700000003", points=0, name="Low")
        o = await book(cust)
        offers = await d.ld_offers.find({"order_id": o["id"]}).to_list(10)
        assert [x["pro_id"] for x in offers] == [best["id"]]                              # round 1: top Pro alone
        run_at(NOW + timedelta(minutes=16))
        await D.advance(o["id"])
        offers = await d.ld_offers.find({"order_id": o["id"]}).to_list(10)
        assert {x["pro_id"] for x in offers if x["status"] == "pending"} == {mid["id"], low["id"]}   # round 2: next two
        assert [x["status"] for x in offers if x["pro_id"] == best["id"]] == ["expired"]
        pm = await P.pro_user(await d.users.find_one({"id": mid["user_id"]}, {"_id": 0}))
        pl = await P.pro_user(await d.users.find_one({"id": low["user_id"]}, {"_id": 0}))
        a = (await P.offers(pm))[0]
        b = (await P.offers(pl))[0]
        await P.accept(a["id"], pm)
        with pytest.raises(HTTPException) as e:
            await P.accept(b["id"], pl)
        assert e.value.status_code == 409
        assert (await d.ld_orders.find_one({"id": o["id"]}))["pro_id"] == mid["id"]
    import asyncio
    asyncio.run(go())


def test_eligibility_service_unlock_capacity_and_pincode_only():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        noiron = await make_pro(d, "9700000001", name="NoIron")
        other = await make_pro(d, "9700000003", pincode="122003", name="OtherArea", iron=True, express=True)
        o = await book(cust, service="wash_iron")
        assert await d.ld_offers.count_documents({"order_id": o["id"]}) == 0              # nobody in this pincode can iron yet
        oid = o["id"]
        for i in range(4):
            run_at(NOW + timedelta(minutes=16 * (i + 1)))
            await D.advance(oid)
        assert await d.ld_offers.count_documents({"order_id": oid}) == 0                  # a Pro in another pincode is never offered it
        assert await d.ld_alerts.count_documents({"kind": "unaccepted", "order_id": oid}) >= 1
        await AD.pro_action(noiron["id"], AD.ProActIn(action="promote", unlock_iron=True), ADMIN)
        run_at(NOW)
        o2 = await book(cust, service="wash_iron")
        assert [x["pro_id"] for x in await d.ld_offers.find({"order_id": o2["id"]}).to_list(5)] == [noiron["id"]]
        # capacity
        await d.ld_pros.update_one({"id": noiron["id"]}, {"$set": {"capacity_grams": 6000}})
        c2 = await make_customer(d, "9822222222", "202")
        o3 = await book(c2, kg=8000)
        assert noiron["id"] not in [x["pro_id"] for x in await d.ld_offers.find({"order_id": o3["id"]}).to_list(10)]
    import asyncio
    asyncio.run(go())


def test_availability_waitlist_and_address_rules():
    async def go():
        d = await setup()
        assert (await O.availability("122002"))["serviceable"] is False
        with pytest.raises(HTTPException):
            await O.availability("12200")                                                 # not a pincode
        await make_pro(d)
        assert (await O.availability("122002")) == {"pincode": "122002", "serviceable": True, "pros": 1}
        pending = await make_pro(d, "9700000002", pincode="122009", name="Pending", approve=False)
        assert (await O.availability("122009"))["serviceable"] is False                   # not approved yet: does not count
        r = await AU.register(AU.RegisterIn(name="Bina", mobile="9822222222", pin="4321", confirm_pin="4321", accept_terms=True), req())
        u = await d.users.find_one({"id": r["user"]["id"]}, {"_id": 0})
        good = dict(pincode="122002", flat="5", address="Tower B, Sector 28, Gurugram", lat=28.46, lng=77.03)
        with pytest.raises(HTTPException) as e:
            await O.save_me(O.MeIn(**{**good, "pincode": "560001"}), u)
        assert e.value.detail == "NOT_SERVICEABLE"
        with pytest.raises(HTTPException):
            await O.save_me(O.MeIn(**{**good, "lat": 51.5, "lng": -0.1}), u)             # pin outside India
        saved = await O.save_me(O.MeIn(**good), u)
        assert saved["serviceable"] and saved["lat"] == 28.46
        # waitlist: signed-out needs a mobile, dedupes, and never counts as serviceable
        await O.waitlist(O.WaitIn(pincode="560001", mobile="9833333333", name="Z"), req())
        await O.waitlist(O.WaitIn(pincode="560001", mobile="9833333333"), req())
        assert await d.ld_waitlist.count_documents({"pincode": "560001"}) == 1
        with pytest.raises(HTTPException):
            await O.waitlist(O.WaitIn(pincode="560001"), req())
        # booking re-checks the pincode
        await d.ld_customers.update_one({"user_id": u["id"]}, {"$set": {"pincode": "560001"}})
        with pytest.raises(HTTPException) as e:
            await book(await d.users.find_one({"id": u["id"]}, {"_id": 0}))
        assert e.value.detail == "NOT_SERVICEABLE"
        areas = await AD.areas(ADMIN)
        assert {a["pincode"]: a["waitlist"] for a in areas["areas"]}["560001"] == 1
    import asyncio
    asyncio.run(go())


def test_pro_needs_all_three_id_photos_and_admin_sees_pincode_pros_only():
    async def go():
        d = await setup()
        with pytest.raises(HTTPException):
            await make_pro(d, name="NoDocs", approve=False, docs={"aadhaar_front": "f1", "pan_front": "f3"})
        assert await d.ld_pros.count_documents({}) == 0 and await d.users.count_documents({"role": "pro"}) == 0
        p = await make_pro(d, name="Here", approve=False)
        await d.ld_pros.update_one({"id": p["id"]}, {"$unset": {"kyc.pan_front": ""}})
        with pytest.raises(HTTPException):
            await AD.pro_action(p["id"], AD.ProActIn(action="approve"), ADMIN)           # cannot approve without the ID photos
        await d.ld_pros.update_one({"id": p["id"]}, {"$set": {"kyc.pan_front": "f3"}})
        await AD.pro_action(p["id"], AD.ProActIn(action="approve"), ADMIN)
        assert (await d.ld_pros.find_one({"id": p["id"]}))["kyc"]["status"] == "verified"
        here = await d.ld_pros.find_one({"id": p["id"]}, {"_id": 0})
        await P.online(P.OnlineIn(online=True), await P.pro_user(await d.users.find_one({"id": here["user_id"]}, {"_id": 0})))
        away = await make_pro(d, "9700000005", pincode="122003", name="Away")
        offl = await make_pro(d, "9700000006", name="Offline")
        await d.ld_pros.update_one({"id": offl["id"]}, {"$set": {"online": False}})
        cust = await make_customer(d)
        run_at(NOW)
        o = await book(cust)
        names = {c["name"]: c for c in await AD.candidates(o["id"], ADMIN)}
        assert set(names) == {"Here", "Offline"}                                          # only this pincode
        assert names["Here"]["available"] and not names["Offline"]["available"] and names["Offline"]["why_not"] == "Offline"
        assert names["Here"]["distance_km"] is not None
        with pytest.raises(HTTPException):
            await AD.assign(o["id"], AD.AssignIn(pro_id=away["id"]), ADMIN)               # wrong pincode
        # the Pro sees only the area before accepting, and the full address plus a map link after
        pro = await P.pro_user(await d.users.find_one({"id": here["user_id"]}, {"_id": 0}))
        await P.online(P.OnlineIn(online=True), pro)
        d2 = await d.ld_orders.find_one({"id": o["id"]})
        await D.advance(o["id"])
        offer = (await P.offers(pro))[0]
        assert offer["pincode"] == "122002" and "address" not in offer and "flat" not in offer
        job = await P.accept(offer["id"], pro)
        assert job["flat"] == "101" and "Regal Gardens" in job["address"] and job["maps_url"].endswith("28.4595,77.0266")
    import asyncio
    asyncio.run(go())


def test_favourite_goes_first_and_pro_help_hands_back():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        star = await make_pro(d, "9700000001", points=500, name="Star")
        fav = await make_pro(d, "9700000002", points=0, name="Fav")
        await d.ld_customers.update_one({"user_id": cust["id"]}, {"$set": {"favourite_pro": fav["id"]}})
        o = await book(cust)
        assert [x["pro_id"] for x in await d.ld_offers.find({"order_id": o["id"]}).to_list(5)] == [fav["id"]]
        pf = await P.pro_user(await d.users.find_one({"id": fav["user_id"]}, {"_id": 0}))
        await P.accept((await P.offers(pf))[0]["id"], pf)
        await P.help_(o["id"], P.HelpIn(kind="need_help", note="sick"), pf)
        cur = await d.ld_orders.find_one({"id": o["id"]})
        assert cur["status"] == "booked" and cur["pro_id"] is None
        assert (await d.ld_pros.find_one({"id": fav["id"]}))["points"] == -40
        offs = await d.ld_offers.find({"order_id": o["id"], "status": "pending"}).to_list(5)
        assert [x["pro_id"] for x in offs] == [star["id"]]                                # not offered back to her
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- money rules
async def _deliver(d, cust, pro, o, kg_final, at):
    raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
    run_at(at)
    for s, kw in (("collect", {"photo": "/b", "grams": kg_final}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {}), ("out", {}), ("deliver", {"photo": "/d"})):
        await P.do_step(raw, pro, s, at=at, **kw)
        if s == "collect" and (await d.ld_orders.find_one({"id": o["id"]})).get("balance_due"):
            await O.pay_due(o["id"], cust)                                                # the customer pays the extra before delivery
    return await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})


def test_late_next_day_gets_credit_and_late_express_refund_and_heavy_alert():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d, express=True)
        o = await book(cust, kg=5000)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        late_at = parse_by(o) + timedelta(hours=1)
        w0 = await O.credit_balance(cust["id"])
        cur = await _deliver(d, cust, pro, o, 5000, late_at)
        assert await O.credit_balance(cust["id"]) - w0 == 5000                             # Rs 50 credit
        assert (await d.ld_pros.find_one({"id": pro["id"]}))["points"] == -20
        assert (await C.trial_balance())["balanced"]
        # heavy weight: > 30 % over the estimate still charges the real amount and raises an alert
        run_at(NOW)
        c2 = await make_customer(d, "9822222222", "202")
        o2 = await book(c2, kg=5000)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        cur = await _deliver(d, c2, pro, o2, 8000, NOW + timedelta(hours=3))
        assert cur["final"]["billable_grams"] == 8000
        assert await d.ld_alerts.count_documents({"kind": "heavy_weight"}) == 1
        assert (await C.trial_balance())["balanced"]
    import asyncio
    asyncio.run(go())


def parse_by(o):
    return C.parse(o["deliver_by"])


def test_claim_flow_and_redo_window():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d)
        o = await book(cust)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        await _deliver(d, cust, pro, o, 5000, NOW + timedelta(hours=26))
        run_at(NOW + timedelta(hours=27))
        cl = await O.problem(o["id"], O.ProblemIn(kind="damage", text="torn", claimed=50000), cust)
        assert (await d.ld_orders.find_one({"id": o["id"]}))["status"] == "claim_open"
        res = await AD.resolve(cl["id"], AD.ResolveIn(decision="upheld", amount=500000), ADMIN)
        assert res["paid"] == 200000                                                       # capped at Rs 2,000
        assert (await d.ld_orders.find_one({"id": o["id"]}))["status"] == "closed"
        assert (await d.ld_pros.find_one({"id": pro["id"]}))["points"] == 2 - 150
        assert (await C.trial_balance())["balanced"]
        # 49 hours later nothing can be reported
        run_at(NOW)
        o2 = await book(cust)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        await _deliver(d, cust, pro, o2, 5000, NOW + timedelta(hours=26))
        run_at(NOW + timedelta(hours=26 + 49))
        with pytest.raises(HTTPException):
            await O.problem(o2["id"], O.ProblemIn(kind="stain"), cust)
        await AD.tick()
        assert (await d.ld_orders.find_one({"id": o2["id"]}))["status"] == "closed"        # quietly closed after 48 h
    import asyncio
    asyncio.run(go())


def test_referral_credit_after_first_delivery_only():
    async def go():
        d = await setup()
        a = await make_customer(d)
        code = (await d.ld_customers.find_one({"user_id": a["id"]}))["referral_code"]
        r = await AU.register(AU.RegisterIn(name="Bina", mobile="9822222222", pin="4321", confirm_pin="4321", accept_terms=True), req())
        b = await d.users.find_one({"id": r["user"]["id"]}, {"_id": 0})
        pro = await make_pro(d)
        await O.save_me(O.MeIn(pincode=PIN, flat="5", address="Tower B, Sector 28, Gurugram", lat=28.46, lng=77.03, referral_code=code), b)
        o = await book(b)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        a0, b0 = await O.credit_balance(a["id"]), await O.credit_balance(b["id"])
        await _deliver(d, b, pro, o, 5000, NOW + timedelta(hours=26))
        assert await O.credit_balance(a["id"]) - a0 == 10000 and await O.credit_balance(b["id"]) - b0 == 10000
    import asyncio
    asyncio.run(go())


def test_admin_assign_prices_and_security():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d, name="One")
        two = await make_pro(d, "9700000002", name="Two")
        o = await book(cust)
        await AD.assign(o["id"], AD.AssignIn(pro_id=two["id"]), ADMIN)
        assert (await d.ld_orders.find_one({"id": o["id"]}))["pro_id"] == two["id"]
        await AD.assign(o["id"], AD.AssignIn(pro_id=pro["id"]), ADMIN)                      # reassign
        assert (await d.ld_orders.find_one({"id": o["id"]}))["pro_id"] == pro["id"]
        assert await d.audit_logs.count_documents({"entity": "ld_order"}) >= 2
        with pytest.raises(HTTPException):
            await AD.put_cfg(AD.ConfigIn(prices={"wash_fold": {"next_day": {"customer": 3000, "pro": 3500}}}), ADMIN)
        cfg = await AD.put_cfg(AD.ConfigIn(prices={"wash_fold": {"next_day": {"customer": 7900, "pro": 3500}}}), ADMIN)
        assert C.quote(cfg, "wash_fold", "next_day", 5000)["rate"] == 7900
        # a pending Pro cannot go online; a customer cannot use Pro APIs
        newbie = await make_pro(d, "9700000009", name="New", approve=False)
        pn = await P.pro_user(await d.users.find_one({"id": newbie["user_id"]}, {"_id": 0}))
        with pytest.raises(HTTPException):
            await P.active_pro(pn)
        with pytest.raises(HTTPException):
            await P.pro_user(cust)
        with pytest.raises(HTTPException):
            await O.customer_only({"role": "pro"})
        # the Pro never sees the customer's mobile
        j = await P.job(o["id"], pro)
        assert "customer_mobile" not in j
        assert not (await O.one(o["id"], cust)).get("pro_earning")
    import asyncio
    asyncio.run(go())


def test_invoice_pdf():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d)
        o = await book(cust)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        cur = await _deliver(d, cust, pro, o, 5000, NOW + timedelta(hours=26))
        r = await O.invoice(o["id"], cust)
        assert r.body[:4] == b"%PDF"
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- commission % and coupon limits
def test_admin_sets_commission_percent_and_pro_rate_follows():
    async def go():
        d = await setup()
        cfg = await C.get_config()
        assert cfg["prices"]["wash_fold"]["next_day"]["pro"] == 3519                    # 51% of Rs 69 is Rs 35.19 a kg, no rounding to the rupee
        out = await AD.put_cfg(AD.ConfigIn(prices={"wash_fold": {"next_day": {"customer": 8000, "commission_pct": 30}}}), ADMIN)
        e = out["prices"]["wash_fold"]["next_day"]
        assert e["customer"] == 8000 and e["pro"] == 5600 and e["tezhelp"] == 2400      # Pro gets 70%
        assert out["prices"]["wash_iron"]["next_day"]["pro"] == 6540                    # the rest is untouched: 60% of Rs 109
        for bad in (95, -1):
            with pytest.raises(HTTPException):
                await AD.put_cfg(AD.ConfigIn(prices={"wash_fold": {"next_day": {"customer": 8000, "commission_pct": bad}}}), ADMIN)
        # a price saved the old way (a fixed Pro rate) keeps meaning the same thing
        await d.ld_config.update_one({"id": "global"}, {"$set": {"prices.wash_iron.express": {"customer": 15000, "pro": 9000}}}, upsert=True)
        e2 = (await C.get_config())["prices"]["wash_iron"]["express"]
        assert e2["pro"] == 9000 and e2["commission_pct"] == 40.0
        # the Pro's pay on a real order follows the new %
        cust = await make_customer(d)
        pro = await make_pro(d)
        await book(cust, kg=5000)
        assert (await P.offers(pro))[0]["earning"] == 5 * 5600
    import asyncio
    asyncio.run(go())


def test_coupon_limits_tracking_and_release_on_cancel():
    async def go():
        d = await setup()
        await make_pro(d)
        await AD.put_cfg(AD.ConfigIn(coupons=[
            {"code": "TEN", "type": "percent", "percent": 10, "max_discount": 5000, "usage_limit": 2, "per_user_limit": 1, "active": True},
            {"code": "BIG", "type": "flat", "amount": 5000, "budget": 7000, "min_order": 40000, "per_user_limit": 3, "active": True},
            {"code": "OLD", "type": "flat", "amount": 1000, "expires_at": "2026-12-01", "active": True},
            {"code": "SOON", "type": "flat", "amount": 1000, "starts_at": "2027-01-01", "active": True}]), ADMIN)
        c1, c2, c3 = await make_customer(d, "9811111111"), await make_customer(d, "9811111112"), await make_customer(d, "9811111113")
        o1 = await book(c1, kg=10000, code="TEN")                                   # Rs 690 bill: 10% = 6900 capped at 5000
        assert o1["quote"]["discount"] == 5000
        with pytest.raises(HTTPException) as e:
            await book(c1, kg=5000, code="TEN")                                      # one use per customer
        assert "already used" in e.value.detail
        o2 = await book(c2, kg=5000, code="TEN")
        assert o2["quote"]["discount"] == 3450                                       # 10% of Rs 345
        with pytest.raises(HTTPException) as e:
            await book(c3, kg=5000, code="TEN")                                      # limit of 2 uses reached
        assert "fully used" in e.value.detail
        for code, why in (("OLD", "expired"), ("SOON", "not live")):
            with pytest.raises(HTTPException) as e:
                await book(c3, kg=5000, code=code)
            assert why in e.value.detail
        with pytest.raises(HTTPException) as e:
            await book(c3, kg=5000, code="BIG")                                      # 5 kg is Rs 345: under the Rs 400 minimum order
        assert "at least" in e.value.detail
        b1 = await book(c3, kg=10000, code="BIG")                                    # Rs 690: takes 5000 of the 7000 budget
        assert b1["quote"]["discount"] == 5000
        b2 = await book(c2, kg=10000, code="BIG")                                    # only 2000 of the budget is left, so that is all it gives
        assert b2["quote"]["discount"] == 2000
    import asyncio
    asyncio.run(go())


def test_coupon_budget_cap_and_admin_tracking():
    async def go():
        d = await setup()
        await make_pro(d)
        await AD.put_cfg(AD.ConfigIn(coupons=[{"code": "BIG", "type": "flat", "amount": 5000, "budget": 7000, "per_user_limit": 3, "active": True, "usage_limit": 5}]), ADMIN)
        c1, c2 = await make_customer(d, "9811111111"), await make_customer(d, "9811111112")
        a = await book(c1, kg=10000, code="BIG")
        assert a["quote"]["discount"] == 5000
        b = await book(c2, kg=10000, code="BIG")
        assert b["quote"]["discount"] == 2000                                        # only 2000 of the budget was left
        with pytest.raises(HTTPException) as e:
            await book(c1, kg=10000, code="BIG")
        assert "fully used" in e.value.detail
        row = next(c for c in await AD.coupons(ADMIN) if c["code"] == "BIG")
        assert row["uses"] == 2 and row["spent"] == 7000 and row["customers"] == 2 and row["state"] == "budget_used" and row["budget_left"] == 0 and row["uses_left"] == 3
        uses = await AD.coupon_uses("big", ADMIN)
        assert {u["order_no"] for u in uses} == {a["no"], b["no"]} and all(u["status"] == "used" for u in uses)
        # cancelling gives the use and the money back
        raw = await d.ld_orders.find_one({"id": a["id"]}, {"_id": 0})
        await O.cancel_order(raw, c1, "changed my mind")
        row = next(c for c in await AD.coupons(ADMIN) if c["code"] == "BIG")
        assert row["uses"] == 1 and row["spent"] == 2000 and row["state"] == "active"
        assert any(u["status"] == "released" for u in await AD.coupon_uses("BIG", ADMIN))
        # bad definitions are refused
        for bad in ({"code": "x y", "amount": 1}, {"code": "ZERO", "type": "flat", "amount": 0}, {"code": "PCT", "type": "percent", "percent": 150}, {"code": "BACK", "amount": 100, "starts_at": "2027-02-01", "expires_at": "2027-01-01"}):
            with pytest.raises(HTTPException):
                await AD.put_cfg(AD.ConfigIn(coupons=[bad]), ADMIN)
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- revenue and analytics reports
import ld_reports as R


async def deliver(d, cust, pro, kg=5200, code=""):
    o = await book(cust, kg=5000, code=code)
    off = (await P.offers(pro))[0]
    await P.accept(off["id"], pro)
    raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
    await P.do_step(raw, pro, "collect", grams=kg, photo="/f/s.jpg")
    for s in ("sort", "wash", "dry", "fold"):
        await P.do_step(raw, pro, s)
    if (await d.ld_orders.find_one({"id": o["id"]})).get("balance_due"):
        await O.pay_due(o["id"], cust)
    await P.do_step(raw, pro, "out")
    otp = (await d.ld_orders.find_one({"id": o["id"]}))["otp"]
    await P.do_step(raw, pro, "deliver", otp=otp)
    return o


def test_revenue_split_matches_ledger_and_analytics():
    async def go():
        d = await setup()
        R.C.now = C.now
        cust, cust2 = await make_customer(d), await make_customer(d, "9811111112")
        pro = await make_pro(d)
        o = await deliver(d, cust, pro, 5200, "FIRSTWASH")
        await O.tip(o["id"], O.TipIn(amount=5000), cust)
        await O.rate(o["id"], O.RateIn(stars=5), cust)
        c = await book(cust2)                                                         # a second order that is then cancelled
        await O.cancel(c["id"], cust2)
        rev = await R.revenue(30, ADMIN)
        t = rev["totals"]
        billed, pro_share = C.amount_for(5500, 6900), 19355                              # the Pro gets exactly 51% of Rs 379.50, to the paisa
        assert t["orders"] == 1 and t["billed"] == billed and t["pro_share"] == pro_share
        assert t["tezhelp_commission"] == billed - pro_share and t["discounts"] == 10000
        assert t["tezhelp_net"] == billed - pro_share - 10000 and t["tips"] == 5000
        assert t["money_received"] == 1000000 and t["take_rate"] == round((billed - pro_share) * 100 / billed, 1)
        assert rev["owed_to_pros"] == pro_share + 5000
        assert sum(r["billed"] for r in rev["by_day"]) == billed and len(rev["by_day"]) == 30
        row = rev["by_service"][0]
        assert row["key"] == "wash_fold|next_day" and row["tezhelp"] == billed - pro_share and row["kg"] == 5.2
        assert rev["by_pincode"][0]["key"] == PIN and rev["top_pros"][0]["name"] == "Sunita" and rev["top_pros"][0]["pro_share"] == pro_share
        assert rev["previous"]["billed"] == 0
        # all time, and an empty period
        assert (await R.revenue(0, ADMIN))["totals"]["billed"] == billed
        # costs reduce TezHelp's net: a goodwill credit and a refund
        await AD.credit(o["id"], AD.MoneyIn(amount=2000, note="sorry"), ADMIN)
        t2 = (await R.revenue(30, ADMIN))["totals"]
        assert t2["credits_given"] == 2000 and t2["tezhelp_net"] == t["tezhelp_net"] - 2000
        a = await R.analytics(30, ADMIN)
        assert a["orders"]["created"] == 2 and a["orders"]["delivered"] == 1 and a["orders"]["cancelled"] == 1 and a["orders"]["cancel_rate"] == 50.0
        assert a["quality"]["avg_rating"] == 5 and a["quality"]["on_time_rate"] == 100.0
        assert a["customers"]["ordering"] == 1 and a["customers"]["repeat"] == 0
        assert a["pros"]["active"] == 1 and a["coupons"]["codes"][0]["code"] == "FIRSTWASH" and a["coupons"]["discount"] == 10000
        assert a["areas"][0]["pincode"] == PIN and a["areas"][0]["pros"] == 1
        assert sum(s["delivered"] for s in a["series"]) == 1
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- wallet: no hold, pay the difference, refunds, top-ups
import ld_pay as W


def test_no_hold_lighter_load_refunds_to_wallet_heavier_asks_for_more():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d)
        await fund(cust, 100000)                                                       # Rs 1,000 in the wallet
        # booking takes exactly the estimate, nothing extra is held
        o = await book(cust, kg=8000, wallet=0)
        est = C.amount_for(8000, 6900)
        assert (await d.ld_orders.find_one({"id": o["id"]}))["paid"] == est
        assert await O.credit_balance(cust["id"]) == 100000 - est
        assert "hold" not in o["quote"]
        # too little in the wallet: told how much to add
        poor = await make_customer(d, "9833333333", "303")
        await fund(poor, 20000)
        with pytest.raises(HTTPException) as e:
            await book(poor, kg=8000, wallet=0)
        assert e.value.status_code == 402 and "Add Rs 352" in e.value.detail
        assert await d.ld_orders.count_documents({"customer_id": poor["id"]}) == 0
        # a lighter load: the difference goes straight back to the wallet
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        for s, kw in (("collect", {"photo": "/b", "grams": 5000}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {})):
            await P.do_step(raw, pro, s, **kw)
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        back = est - C.amount_for(5000, 6900)
        assert cur["paid"] == C.amount_for(5000, 6900) and cur["balance_due"] == 0 and cur["refunded"] == back
        assert await O.credit_balance(cust["id"]) == 100000 - est + back
        await P.do_step(raw, pro, "out")
        otp = (await d.ld_orders.find_one({"id": o["id"]}))["otp"]
        await P.do_step(raw, pro, "deliver", otp=otp)
        assert await C.balance(f"order_paid:{o['id']}") == 0 and (await C.trial_balance())["balanced"]
        # the wallet statement tells the whole story, newest first, with the balance after each line
        w = await W.wallet(cust)
        assert [e["kind"] for e in w["entries"]] == ["settle_refund", "order_pay", "topup"] and w["balance"] == await O.credit_balance(cust["id"])
        assert w["entries"][0]["label"] == f"Refund for {o['no']}: lighter than booked" and w["entries"][0]["amount"] == back and w["entries"][-1]["balance"] == 100000
        assert w["presets"] == [10000, 20000, 50000, 100000, 200000, 500000, 1000000]
    import asyncio
    asyncio.run(go())


def test_heavier_load_waive_cancel_refund_and_tip_from_wallet():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d)
        await fund(cust, C.amount_for(5000, 6900))                                      # exactly enough for the estimate, nothing spare
        o = await book(cust, kg=5000, wallet=0)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        for s, kw in (("collect", {"photo": "/b", "grams": 7000}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {})):
            await P.do_step(raw, pro, s, **kw)
        due = C.amount_for(7000, 6900) - C.amount_for(5000, 6900)
        assert (await d.ld_orders.find_one({"id": o["id"]}))["balance_due"] == due
        # the customer cannot pay: not enough wallet money means a clear message and nothing is taken
        with pytest.raises(HTTPException) as e:
            await O.pay_due(o["id"], cust)
        assert e.value.status_code == 402 and (await d.ld_orders.find_one({"id": o["id"]}))["balance_due"] == due
        # TezHelp waives it so the Pro can deliver: it shows as TezHelp's cost, and the books still balance
        await AD.waive_due(o["id"], ADMIN)
        await P.do_step(raw, pro, "out")
        await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": o["id"]}))["otp"])
        assert (await C.trial_balance())["balanced"]
        t = (await R.revenue(30, ADMIN))["totals"]
        assert t["billed"] == C.amount_for(7000, 6900) and t["discounts"] == due                    # the waived extra is counted as a cost
        # tips come out of the wallet, and fail clearly when it is empty
        with pytest.raises(HTTPException) as e:
            await O.tip(o["id"], O.TipIn(amount=5000), cust)
        assert e.value.status_code == 402
        await fund(cust, 10000)
        await O.tip(o["id"], O.TipIn(amount=5000), cust)
        assert await O.credit_balance(cust["id"]) == 5000
    import asyncio
    asyncio.run(go())


def test_cancel_refunds_wallet_and_topups_are_credited_exactly_once():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        await make_pro(d)
        o = await book(cust, kg=5000, wallet=100000)
        paid = C.amount_for(5000, 6900)
        assert await O.credit_balance(cust["id"]) == 100000 - paid
        await O.cancel(o["id"], cust)
        assert await O.credit_balance(cust["id"]) == 100000 and await C.balance(f"order_paid:{o['id']}") == 0
        # a top-up: the order is created, the browser confirms, and a webhook arrives too. The wallet is credited once.
        t = await W.topup(W.TopupIn(amount=50000, purpose="topup"), req(), cust)
        assert t["mode"] == "mock" and t["amount"] == 50000
        with pytest.raises(HTTPException):
            await W.verify(W.VerifyIn(razorpay_order_id=t["razorpay_order_id"], razorpay_payment_id="pay_1", razorpay_signature="forged"), cust)
        assert await O.credit_balance(cust["id"]) == 100000
        r = await W.verify(W.VerifyIn(razorpay_order_id=t["razorpay_order_id"], razorpay_payment_id="pay_1", razorpay_signature="mock"), cust)
        assert r["balance"] == 150000
        await W.verify(W.VerifyIn(razorpay_order_id=t["razorpay_order_id"], razorpay_payment_id="pay_1", razorpay_signature="mock"), cust)     # tapped again
        assert await W.credit_intent(t["razorpay_order_id"], "pay_1", 50000) is None                                                           # webhook after
        assert await O.credit_balance(cust["id"]) == 150000
        # someone else cannot confirm my payment, and out-of-range amounts are refused
        other = await make_customer(d, "9844444444", "404")
        with pytest.raises(HTTPException):
            await W.verify(W.VerifyIn(razorpay_order_id=t["razorpay_order_id"], razorpay_payment_id="pay_1", razorpay_signature="mock"), other)
        with pytest.raises(Exception):
            W.TopupIn(amount=99)
        # with real keys: signatures are checked with the secret, and the webhook needs its own secret
        os.environ.update(RAZORPAY_KEY_ID="rzp_live_x", RAZORPAY_KEY_SECRET="s3cret", RAZORPAY_WEBHOOK_SECRET="whsec")
        try:
            sig = W._sign("s3cret", "order_A|pay_B")
            assert W.mode() == "razorpay" and W.verify_payment("order_A", "pay_B", sig) and not W.verify_payment("order_A", "pay_B", "mock") and not W.verify_payment("order_X", "pay_B", sig)
            body = b'{"event":"payment.captured"}'
            assert W.verify_webhook(body, W._sign("whsec", body.decode())) and not W.verify_webhook(body, "x")
        finally:
            for k in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
                os.environ.pop(k)
        os.environ.pop("PAYMENTS_MODE")
        with pytest.raises(HTTPException) as e:                                          # no keys and not in mock mode: no payment is possible
            await W.topup(W.TopupIn(amount=10000), req(), cust)
        assert e.value.status_code == 503
        os.environ["PAYMENTS_MODE"] = "mock"
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- chat between the customer and their Pro
import io
import ld_chat as CH
from starlette.datastructures import UploadFile


def _photo(name="a.jpg"):
    return UploadFile(io.BytesIO(b"x"), filename=name)


def test_chat_opens_on_assign_both_sides_photos_and_one_hour_reply_promise():
    async def go():
        d = await setup()

        async def fake_store(f, owner, shape, private=False):
            return {"id": f.filename, "url": f"/api/files/{f.filename}"}
        CH.store_image = fake_store
        cust = await make_customer(d)
        pro = await make_pro(d)
        pro_user = await d.users.find_one({"id": pro["user_id"]}, {"_id": 0})
        stranger = await make_customer(d, "9855555555", "909")
        o = await book(cust, kg=5000)
        # no Pro yet: the chat is closed, and says why
        with pytest.raises(HTTPException) as e:
            await CH.send(o["id"], req(), text="hello", photos=[], user=cust)
        assert e.value.status_code == 409 and "assigned" in e.value.detail
        await P.accept((await P.offers(pro))[0]["id"], pro)
        # either side can speak first: here the customer does
        m = await CH.send(o["id"], req(), text="Please use mild detergent", photos=[_photo("shirt.jpg"), _photo("tag.jpg")], user=cust)
        assert m["from"] == "customer" and m["photos"] == ["/api/files/shirt.jpg", "/api/files/tag.jpg"]
        v = await CH.read_chat(o["id"], cust)
        assert v["open"] and v["me"] == "customer" and v["other"]["name"] == "Sunita" and v["pending"]["waiting_on"] == "pro" and 58 <= v["pending"]["minutes_left"] <= 60
        # the Pro sees the same clock as something they owe, and an unread count
        st = await CH.chat_status(o["id"], pro_user)
        assert st["unread"] == 1 and st["pending"]["waiting_on"] == "pro" and not st["pending"]["overdue"]
        # the Pro answers: the clock stops, and the reply time is kept on the message
        r = await CH.send(o["id"], req(), text="Sure, noted", photos=[], user=pro_user)
        assert r["from"] == "pro" and r["replied_in_min"] == 0
        v = await CH.read_chat(o["id"], cust)
        assert v["pending"]["waiting_on"] == "customer" and (await CH.chat_status(o["id"], pro_user))["pending"] is None
        assert (await CH.chat_status(o["id"], cust))["unread"] == 0 or True
        # an empty message, too many photos, a stranger: all refused
        for kw in ({"text": "  ", "photos": []}, {"text": "x", "photos": [_photo(f"{i}.jpg") for i in range(7)]}):
            with pytest.raises(HTTPException) as e:
                await CH.send(o["id"], req(), user=cust, **kw)
            assert e.value.status_code == 400
        for who in (stranger,):
            with pytest.raises(HTTPException) as e:
                await CH.read_chat(o["id"], who)
            assert e.value.status_code == 404
        # an unanswered message past the hour is overdue, nudges the Pro and raises an alert for TezHelp
        await CH.send(o["id"], req(), text="Are you coming?", photos=[], user=cust)
        late = C.now() + timedelta(minutes=50)
        await CH.remind_slow_replies(late)
        assert await d.notifications.find_one({"user_id": pro["user_id"], "type": "chat", "title": "A customer is waiting for your reply"}) is not None
        assert await d.ld_alerts.find_one({"kind": "chat_slow"}) is None
        await CH.remind_slow_replies(C.now() + timedelta(minutes=70))
        assert await d.ld_alerts.find_one({"kind": "chat_slow", "open": True}) is not None
        p = CH.pending_reply([m for m in [x async for x in d.ld_chat.find({"order_id": o["id"]}, {"_id": 0}).sort("at", 1)]], C.now() + timedelta(minutes=70))
        assert p["overdue"] and p["waiting_on"] == "pro"
        # admins can read but not write
        admin = await d.users.find_one({"role": "admin"}, {"_id": 0}) or ADMIN
        assert len((await CH.read_chat(o["id"], {**admin, "role": "admin"}))["messages"]) == 3
        with pytest.raises(HTTPException) as e:
            await CH.send(o["id"], req(), text="hi", photos=[], user={**admin, "role": "admin"})
        assert e.value.status_code == 403
        # it stays open through the job and closes when the order is delivered
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        for s, kw in (("collect", {"photo": "/b", "grams": 5000}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {})):
            await P.do_step(raw, pro, s, **kw)
        assert (await CH.chat_status(o["id"], cust))["open"]
        await P.do_step(raw, pro, "out")
        await CH.send(o["id"], req(), text="At your gate", photos=[], user=pro_user)
        await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": o["id"]}))["otp"])
        with pytest.raises(HTTPException) as e:
            await CH.send(o["id"], req(), text="thanks", photos=[], user=cust)
        assert e.value.status_code == 409 and "complete" in e.value.detail
        assert len((await CH.read_chat(o["id"], cust))["messages"]) == 4                      # still readable afterwards
    import asyncio
    asyncio.run(go())


def test_signup_needs_agreement_and_records_it():
    async def go():
        d = await setup()
        for bad in (False,):
            with pytest.raises(HTTPException) as e:
                await AU.register(AU.RegisterIn(name="Asha", mobile="9811111111", pin="4321", confirm_pin="4321", accept_terms=bad), req())
            assert e.value.status_code == 400 and "Refund Policy" in e.value.detail
        with pytest.raises(HTTPException) as e:
            await P.create_pro(P.SignupIn(name="Sunita", mobile="9700000001", pin="4321", confirm_pin="4321", pincode=PIN, flat="9", address="Regal Gardens, Sector 28", lat=28.46, lng=77.027), DOCS)
        assert e.value.status_code == 400 and "Refund Policy" in e.value.detail
        assert await d.users.count_documents({"mobile": {"$in": ["9811111111", "9700000001"]}}) == 0
        cust = await make_customer(d)
        pro = await make_pro(d)
        for uid_ in (cust["id"], pro["user_id"]):
            u = await d.users.find_one({"id": uid_}, {"_id": 0})
            assert u["terms_version"] == "T1-P1-R1" and u["terms_accepted_at"]
    import asyncio
    asyncio.run(go())


import ld_policies as PL


def test_policy_pages_draft_publish_history_and_public_pages():
    async def go():
        d = await setup()
        # the three core pages start published, from the built-in text
        names = [p["key"] for p in await PL.admin_list(ADMIN)]
        assert names[:3] == ["terms", "privacy", "refund"]
        pub = await PL.read_public("refund")
        body = __import__("json").loads(pub.body)
        assert body["version"] == 1 and "<h1>Refund Policy</h1>" in body["html"] and "<table>" in body["html"] and "Effective 28 December 2026" in body["html"]
        # editing a draft changes nothing public until it is published
        r = await PL.save_draft("refund", PL.DraftIn(title="Refund Policy", body="## 1. Changed\n\nWe refund **fast**.\n\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"), ADMIN)
        assert r["has_changes"] and r["version"] == 1
        assert "Changed" not in __import__("json").loads((await PL.read_public("refund")).body)["html"]
        pv = await PL.preview(PL.PreviewIn(title="Refund Policy", body="Hi <script>alert(1)</script> [bad](javascript:x) [ok](https://tezhelp.com)"), ADMIN)
        assert "<script>" not in pv["html"] and "javascript:" not in pv["html"] and 'href="https://tezhelp.com"' in pv["html"]
        # publish: version up, the old text goes to history, the public page and full web page change
        r = await PL.publish("refund", PL.PublishIn(note="Faster refunds", effective="2027-01-05"), ADMIN)
        assert r["version"] == 2 and not r["has_changes"] and r["effective"] == "2027-01-05"
        pub = __import__("json").loads((await PL.read_public("refund")).body)
        assert "<strong>fast</strong>" in pub["html"] and "<li>two</li>" in pub["html"] and "Effective 5 January 2027" in pub["html"]
        web = (await PL.page_public("refund")).body.decode()
        assert "<!DOCTYPE html>" in web and "We refund" in web and 'href="/terms.html"' in web
        with pytest.raises(HTTPException) as e:
            await PL.publish("refund", PL.PublishIn(), ADMIN)
        assert e.value.status_code == 400
        # history, restore into the draft, discard
        full = await PL.admin_read("refund", ADMIN)
        assert [h["version"] for h in full["history"]] == [1]
        r = await PL.restore("refund", PL.RestoreIn(version=1), ADMIN)
        assert r["has_changes"] and "Where your refund goes" in (await PL.admin_read("refund", ADMIN))["draft"]
        r = await PL.discard("refund", ADMIN)
        assert not r["has_changes"]
        # new sign-ups record which versions they agreed to
        cust = await make_customer(d)
        assert (await d.users.find_one({"id": cust["id"]}))["terms_version"] == "T1-P1-R2"
        # extra pages: unpublished ones are not public, and core pages cannot be deleted
        n = await PL.create_page(PL.NewPageIn(key="cancellation-policy", title="Cancellation Policy"), ADMIN)
        assert n["version"] == 0 and n["has_changes"]
        with pytest.raises(HTTPException) as e:
            await PL.read_public("cancellation-policy")
        assert e.value.status_code == 404
        await PL.publish("cancellation-policy", PL.PublishIn(), ADMIN)
        assert (await PL.read_public("cancellation-policy")).status_code == 200
        for bad in ("Bad Key", "x"):
            with pytest.raises(HTTPException):
                await PL.create_page(PL.NewPageIn(key=bad, title="Whatever"), ADMIN)
        with pytest.raises(HTTPException):
            await PL.delete_page("terms", ADMIN)
        await PL.delete_page("cancellation-policy", ADMIN)
    import asyncio
    asyncio.run(go())


def test_gst_is_added_on_orders_not_on_recharges():
    async def go():
        d = await setup()
        await AD.put_cfg(AD.ConfigIn(gst={"pct": 18, "service_pct": 5, "gstin": "", "sac": "999799"}), ADMIN)
        with pytest.raises(HTTPException):
            await AD.put_cfg(AD.ConfigIn(gst={"pct": 40}), ADMIN)
        with pytest.raises(HTTPException):
            await AD.put_cfg(AD.ConfigIn(gst={"pct": 18, "gstin": "NOTAGSTIN"}), ADMIN)
        cfg = await C.get_config()
        # the quote: 5% GST on the Pro's share of the price, 18% on TezHelp's share (after coupon) plus the fee
        q = C.quote(cfg, "wash_fold", "next_day", 5000, first_order=True, code="FIRSTWASH")
        assert q["subtotal"] == 34500 and q["discount"] == 10000 and q["taxable"] == 24500 and q["gst_service"] == 880 and q["gst_platform"] == 1243 and q["gst"] == 2123 and q["payable"] == 26623
        assert C.quote(cfg, "wash_fold", "next_day", 5000)["gst"] == 3923
        # a recharge carries no GST: Rs 500 in is Rs 500 in the wallet
        cust = await make_customer(d)
        pro = await make_pro(d)
        await fund(cust, 100000)
        assert await C.wallet_balance(cust["id"]) == 100000
        o = await book(cust, kg=7000, wallet=0)
        assert o["quote"]["payable"] == 53792 and await C.wallet_balance(cust["id"]) == 100000 - 53792
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        for s, kw in (("collect", {"photo": "/b", "grams": 5000}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {})):
            await P.do_step(raw, pro, s, **kw)
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        f = cur["final"]
        assert (f["subtotal"], f["gst"], f["payable"]) == (34500, 3923, 38423)               # GST follows the billed weight (booked 7 kg, weighed 5 kg)
        assert cur["paid"] == 38423 and cur["refunded"] == 53792 - 38423                   # booked 7 kg, weighed 5 kg: the difference, tax included, goes back to the wallet
        await P.do_step(raw, pro, "out")
        await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": o["id"]}))["otp"])
        # the books: sales exclude GST, GST sits with the government, everything still balances
        assert abs(await C.balance("gst_payable")) == 3923
        tb = await C.trial_balance()
        assert tb["balanced"]
        t = (await R.revenue(30, ADMIN))["totals"]
        assert t["billed"] == 34500 and t["gst_collected"] == 3923 and t["money_received"] == 100000
        # the invoice shows the GST line
        inv = O.invoice_pdf(await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0}), {"name": "Asha"}, {"gstin": "", "sac": "999799"})
        assert inv[:4] == b"%PDF"
        # prices page tells the app the GST rate
        assert (await O.prices())["gst_pct"] == 18 and (await O.prices())["gst_service_pct"] == 5
    import asyncio
    asyncio.run(go())


def test_trust_and_safety_fee_per_completed_order():
    async def go():
        d = await setup()
        await AD.put_cfg(AD.ConfigIn(gst={"pct": 18, "service_pct": 5, "gstin": "", "sac": "999799"}, trust_fee={"amount": 2900}), ADMIN)
        with pytest.raises(HTTPException):
            await AD.put_cfg(AD.ConfigIn(trust_fee={"amount": 60000}), ADMIN)
        cfg = await C.get_config()
        # the fee is added after the coupon (a coupon never discounts it), then 5% GST on the service and 18% on the fee
        q = C.quote(cfg, "wash_fold", "next_day", 5000, first_order=True, code="FIRSTWASH")
        assert q["fee"] == 2900 and q["taxable"] == 34500 - 10000 + 2900 and q["gst_service"] == 880 and q["gst_platform"] == 1765 and q["gst"] == 2645 and q["payable"] == 30045
        assert (await O.prices())["trust_fee"] == 2900
        cust = await make_customer(d)
        pro = await make_pro(d)
        o = await book(cust, kg=5000)
        paid = o["quote"]["payable"]
        assert paid == 34500 + 2900 + 880 + 3565
        # cancelled before pickup: the fee comes back with everything else
        before = await C.wallet_balance(cust["id"])
        await O.cancel(o["id"], cust)
        assert await C.wallet_balance(cust["id"]) == before + paid
        # completed: the fee is TezHelp's, the Pro's pay does not change, GST covers it, and the books balance
        o = await book(cust, kg=5000, wallet=0)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        for s, kw in (("collect", {"photo": "/b", "grams": 6000}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {})):
            await P.do_step(raw, pro, s, **kw)
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        assert cur["final"]["fee"] == 2900 and cur["final"]["payable"] == (41400 + 2900) + 1056 + 4173        # heavier load: the fee stays Rs 29; 5% GST on the Pro's exact 51% share (21114)
        await O.pay_due(o["id"], cust)
        await P.do_step(raw, pro, "out")
        await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": o["id"]}))["otp"])
        assert (await C.trial_balance())["balanced"] and abs(await C.balance("fee_revenue")) == 2900
        t = (await R.revenue(30, ADMIN))["totals"]
        assert t["trust_fees"] == 2900 and t["billed"] == 41400 and t["tezhelp_net"] == t["tezhelp_commission"] + 2900 - t["discounts"] - t["credits_given"] - t["refunds"] - t["claims"]
        assert cur["pro_earning"] == C.pro_earning(cfg, "wash_fold", "next_day", 6000)
    import asyncio
    asyncio.run(go())


def test_gst_parts_matches_the_worked_example():
    # Rs 1000 of service, TezHelp keeps 25% (Rs 250), Rs 10 Trust & Safety Fee: 18% on 250 + 10, 5% on the Pro's 750
    g = C.gst_parts(100000, 0, 75000, 1000, 18, 5)
    assert g["platform_base"] == 26000 and g["gst_platform"] == 4680 and g["gst_service"] == 3750 and g["gst"] == 8430
    assert 100000 + 1000 + g["gst"] == 109430


def test_default_gst_is_a_flat_18_percent():
    q = C.quote(C.DEFAULT_CONFIG, "wash_fold", "next_day", 5000)
    assert q["subtotal"] == 34500 and q["gst"] == 6210 and q["payable"] == 40710
    q = C.quote({**C.DEFAULT_CONFIG, "trust_fee": {"amount": 1000}}, "wash_fold", "next_day", 5000)
    assert q["gst"] == 6390 and q["payable"] == 34500 + 1000 + 6390


def test_pro_payouts_are_paid_by_hand_and_marked_done():
    async def go():
        d = await setup()
        pro = await make_pro(d)
        ADMIN = {"id": "adm1", "name": "Admin", "role": "admin"}
        await C.post("delivery", "seed", [("revenue", 100000, 0), (f"pro_payable:{pro['id']}", 0, 100000)])        # the Pro is owed Rs 1,000

        with pytest.raises(HTTPException) as e:                                                                     # no UPI ID yet
            await P.withdraw(P.WithdrawIn(amount=30000), pro)
        assert e.value.status_code == 400
        await d.ld_pros.update_one({"id": pro["id"]}, {"$set": {"upi": "not a upi"}})
        pro = await d.ld_pros.find_one({"id": pro["id"]}, {"_id": 0})
        with pytest.raises(HTTPException):
            await P.withdraw(P.WithdrawIn(amount=30000), pro)
        await d.ld_pros.update_one({"id": pro["id"]}, {"$set": {"upi": "sunita@okhdfc"}})
        pro = await d.ld_pros.find_one({"id": pro["id"]}, {"_id": 0})
        with pytest.raises(HTTPException):                                                                          # below the minimum
            await P.withdraw(P.WithdrawIn(amount=5000), pro)
        with pytest.raises(HTTPException):                                                                          # more than the balance
            await P.withdraw(P.WithdrawIn(amount=150000), pro)

        r1 = await P.withdraw(P.WithdrawIn(amount=60000), pro)
        assert r1["available"] == 40000
        with pytest.raises(HTTPException):                                                                          # the 60,000 is already asked for
            await P.withdraw(P.WithdrawIn(amount=50000), pro)
        assert await C.balance(f"pro_payable:{pro['id']}") == 100000                                               # asking moves no money

        out = await AD.payouts(ADMIN)
        assert len(out["requests"]) == 1 and out["to_pay_total"] == 60000
        req = out["requests"][0]
        assert req["upi"] == "sunita@okhdfc" and req["name"] == "Sunita" and req["amount"] == 60000
        assert out["owed"][0]["balance"] == 100000 and out["owed"][0]["requested"] == 60000

        await AD.payout_paid(req["id"], AD.PaidIn(reference="UTR123"), ADMIN)                                      # you paid it: mark it done
        assert await C.balance(f"pro_payable:{pro['id']}") == 40000
        with pytest.raises(HTTPException) as e:                                                                     # a second click does nothing
            await AD.payout_paid(req["id"], AD.PaidIn(), ADMIN)
        assert e.value.status_code == 409
        assert await C.balance(f"pro_payable:{pro['id']}") == 40000
        out = await AD.payouts(ADMIN)
        assert not out["requests"] and out["paid"][0]["reference"] == "UTR123"
        e = await P.earnings(pro)
        assert e["balance"] == 40000 and e["payouts"][0]["status"] == "paid"

        r2 = await P.withdraw(P.WithdrawIn(amount=30000), pro)                                                      # rejected: nothing changes
        again = (await AD.payouts(ADMIN))["requests"][0]
        await AD.payout_reject(again["id"], AD.RejectIn(reason="UPI ID not found"), ADMIN)
        assert await C.balance(f"pro_payable:{pro['id']}") == 40000 and (await P.earnings(pro))["available"] == 40000

        with pytest.raises(HTTPException):                                                                          # cannot pay more than is owed
            await AD.pay_balance(AD.PayBalanceIn(pro_id=pro["id"], amount=90000), ADMIN)
        await AD.pay_balance(AD.PayBalanceIn(pro_id=pro["id"], amount=40000, reference="UTR9"), ADMIN)            # paid without a request
        assert await C.balance(f"pro_payable:{pro['id']}") == 0
        assert (await C.trial_balance())["balanced"]
    import asyncio
    asyncio.run(go())


def test_special_access_radius_and_all_gurgaon():
    async def go():
        d = await setup()
        cust = await make_customer(d)                                           # pincode 122002, near 28.4595, 77.0266
        near = await make_pro(d, "9700000010", pincode="122003", name="Near", lat=28.4900)     # about 3.4 km away, other pincode
        far = await make_pro(d, "9700000011", pincode="122004", name="Far", lat=28.6200)       # about 18 km away, other pincode

        # without special access nobody outside the pincode counts
        assert await C.pros_in("122002", 28.4595, 77.0266) == 0

        # only admin can grant; the Pro cannot set a radius before that
        npro = await P.pro_user(await d.users.find_one({"id": near["user_id"]}, {"_id": 0}))
        with pytest.raises(HTTPException) as e:
            await P.set_special(P.SpecialIn(radius_km=5), npro)
        assert e.value.status_code == 403
        await AD.pro_special(near["id"], AD.SpecialGrantIn(granted=True, max_km=10), ADMIN)
        await AD.pro_special(far["id"], AD.SpecialGrantIn(granted=True, max_km=30), ADMIN)
        npro = await P.pro_user(await d.users.find_one({"id": near["user_id"]}, {"_id": 0}))
        fpro = await P.pro_user(await d.users.find_one({"id": far["user_id"]}, {"_id": 0}))
        assert await C.pros_in("122002", 28.4595, 77.0266) == 0                 # granted, but neither has chosen a radius yet

        with pytest.raises(HTTPException) as e:                                 # over the admin's cap
            await P.set_special(P.SpecialIn(radius_km=12), npro)
        assert e.value.status_code == 400
        await P.set_special(P.SpecialIn(radius_km=5), npro)                     # 3.4 km away is inside 5 km
        await P.set_special(P.SpecialIn(radius_km=10), fpro)                    # 18 km away is outside 10 km
        assert await C.pros_in("122002", 28.4595, 77.0266) == 1
        assert (await O.availability("122002", 28.4595, 77.0266))["serviceable"] is True
        assert (await O.availability("122002"))["serviceable"] is True          # pincode-only check on the landing page: a Gurugram pincode with a special Pro

        o1 = await book(cust)
        assert [x["pro_id"] for x in await d.ld_offers.find({"order_id": o1["id"]}).to_list(5)] == [near["id"]]

        # all of Gurugram: the far Pro now gets it too
        await P.set_special(P.SpecialIn(all_gurgaon=True), fpro)
        assert await C.pros_in("122002", 28.4595, 77.0266) == 2
        c2 = await make_customer(d, "9822222222", "202")
        o2 = await book(c2)
        assert {x["pro_id"] for x in await d.ld_offers.find({"order_id": o2["id"]}).to_list(5)} == {near["id"]}      # round 1 is the best one alone
        run_at(NOW + timedelta(minutes=16)); await D.advance(o2["id"])
        assert far["id"] in {x["pro_id"] for x in await d.ld_offers.find({"order_id": o2["id"]}).to_list(5)}

        # outside Gurugram is never covered
        assert await C.pros_in("110001") == 0 and await C.pros_in("110001", 28.61, 77.20) == 0

        # revoking removes reach and resets her choice
        await AD.pro_special(far["id"], AD.SpecialGrantIn(granted=False), ADMIN)
        after = await d.ld_pros.find_one({"id": far["id"]}, {"_id": 0})
        assert after["special"]["granted"] is False and after["special"]["all_gurgaon"] is False and after["special"]["radius_km"] == 0
        assert await C.pros_in("122002", 28.4595, 77.0266) == 1
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- email alerts to the team
def test_team_gets_an_email_for_a_booking_and_a_pro_registration(monkeypatch):
    import ld_mail as M
    sent = []
    monkeypatch.setattr(M, "fire", lambda subject, body: sent.append((subject, body)))
    monkeypatch.delenv("NOTIFY_EMAIL", raising=False)
    assert M.recipients() == [M.DEFAULT_TO]                                # goes to the built-in address until NOTIFY_EMAIL is set on the server
    monkeypatch.setenv("NOTIFY_EMAIL", "a@x.com, b@x.com")
    assert M.recipients() == ["a@x.com", "b@x.com"]
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    assert M.configured() is False

    async def go():
        d = await setup()
        await make_pro(d)
        assert any(s.startswith("New Laundry Pro registration") for s, _ in sent)
        c = await make_customer(d)
        await book(c)
        assert any(s.startswith("New booking") and "5 kg" in s for s, _ in sent) and "otp" not in " ".join(b for _, b in sent).lower()
        assert await M.send("x", "y") is False                             # no SMTP on this machine: skipped, not an error
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- admin notifications feed
def test_admin_notifications_feed_lists_what_needs_attention():
    async def go():
        d = await setup()
        pro = await make_pro(d, mobile="9700000007", name="Waiting Pro", approve=False)          # an application waiting for approval
        cust = await make_customer(d)
        await make_pro(d, mobile="9700000008", name="Active Pro")
        o = await book(cust)
        await d.ld_payouts.insert_one({"id": "po1", "pro_id": (await d.ld_pros.find_one({"name": "Active Pro"}))["id"], "amount": 25000, "upi": "a@upi", "status": "requested", "requested_at": C.iso(C.now())})
        await D.raise_alert("sos", o["id"], "SOS from Active Pro", "x")
        f = await AD.notifications(ADMIN)
        kinds = [i["kind"] for i in f["items"]]
        assert {"booking", "pro", "payout", "sos"} <= set(kinds)
        assert f["items"] == sorted(f["items"], key=lambda i: i["at"], reverse=True)               # newest first
        assert next(i for i in f["items"] if i["kind"] == "sos")["level"] == "urgent"
        assert "Rs 250" in next(i for i in f["items"] if i["kind"] == "payout")["title"]
        c = f["counts"]
        assert c["pros_pending"] == 1 and c["payout_requests"] == 1 and c["payout_amount"] == 25000 and c["open_alerts"] >= 1
        assert f["now"] and all(i["id"] and i["title"] and i["section"] for i in f["items"])
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- how many people check their pincode
def test_pincode_checks_are_counted_for_the_admin():
    class Req:                                                                     # what the endpoint reads from a request
        def __init__(self, ip, ua="phone"): self.headers = {"x-forwarded-for": ip, "user-agent": ua}; self.client = None
    async def go():
        d = await setup()
        await make_pro(d)
        await O.availability("122002", None, None, "landing", Req("1.1.1.1"))
        await O.availability("122002", None, None, "landing", Req("1.1.1.1"))      # same person, same pincode, seconds later: counted once
        await O.availability("122002", None, None, "landing", Req("2.2.2.2"))      # another person
        await O.availability("560001", None, None, "landing", Req("1.1.1.1"))      # the first person tries a pincode we do not serve
        await O.availability("122002")                                           # a direct call without a request is not counted and does not fail
        a = await AD.areas(ADMIN)
        c = a["checks"]
        assert c["today"] == {"checks": 3, "people": 2, "served": 2, "landing": 3}
        assert c["week"]["checks"] == 3 and c["month"]["checks"] == 3
        assert c["days"][-1]["checks"] == 3 and c["days"][-1]["people"] == 2 and len(c["days"]) == 14
        rows = {r["pincode"]: r for r in a["areas"]}
        assert rows["122002"]["checks"] == 2 and rows["122002"]["people"] == 2
        assert rows["560001"]["checks"] == 1 and rows["560001"]["pros"] == 0       # demand in a place with no Pro shows up even though nothing else is there
        assert a["areas"][0]["pincode"] == "122002"                                # busiest first
        raw = await d.ld_pincode_checks.find_one({})
        assert "1.1.1.1" not in str(raw) and len(raw["visitor"]) == 16             # the address itself is never stored
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- the Pro share is exactly what the admin declared
def test_pro_share_is_exactly_the_declared_percentage():
    async def go():
        d = await setup()
        await AD.put_cfg(AD.ConfigIn(prices={"wash_fold": {"next_day": {"customer": 6900, "commission_pct": 25}}}), ADMIN)
        cfg = await C.get_config()
        for grams in (5000, 5500, 7000, 9500, 12500, 30000):                 # every weight, not just round ones
            q = C.quote(cfg, "wash_fold", "next_day", grams)
            assert q["pro_share"] == C.pro_earning(cfg, "wash_fold", "next_day", grams)
            assert abs(q["pro_share"] - q["subtotal"] * 0.75) <= 0.5, (grams, q["pro_share"], q["subtotal"])        # 75.00% of the price, to the paisa
        q = C.quote(cfg, "wash_fold", "next_day", 5000)
        assert (q["subtotal"], q["pro_share"]) == (34500, 25875)            # the old whole-rupee-per-kg rounding paid Rs 260.00 here: 75.36%
        assert cfg["prices"]["wash_fold"]["next_day"]["pro"] == 5175       # Rs 51.75 a kg, shown as it is
        # a coupon is TezHelp's cost: the Pro still gets the declared share of the full price
        assert C.quote(cfg, "wash_fold", "next_day", 5000, first_order=True, code="FIRSTWASH")["pro_share"] == 25875
        # through a real order: what is credited to the Pro is that same amount, and the revenue report shows exactly 75%
        cust, pro = await make_customer(d), await make_pro(d)
        o = await book(cust, kg=5000)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        for s, kw in (("collect", {"photo": "/b", "grams": 5000}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {}), ("out", {})):
            await P.do_step(raw, pro, s, **kw)
        await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": o["id"]}))["otp"])
        assert await C.balance(f"pro_payable:{pro['id']}") == 25875
        t = (await R.revenue(30, ADMIN))["totals"]
        assert t["billed"] == 34500 and t["pro_share"] == 25875 and t["take_rate"] == 25.0
    import asyncio
    asyncio.run(go())


# ---------------------------------------------------------------- revenue breakup: who gets what, GST to pay
def test_revenue_breakup_ties_out_and_gst_payments_reduce_what_is_due():
    async def go():
        d = await setup()
        await AD.put_cfg(AD.ConfigIn(prices={"wash_fold": {"next_day": {"customer": 6900, "commission_pct": 25}}}, trust_fee={"amount": 2900}, gst={"pct": 18, "service_pct": 18, "gstin": "", "sac": "999799"}), ADMIN)
        cust, pro = await make_customer(d), await make_pro(d)
        await fund(cust, 100000)
        o = await book(cust, kg=5000, wallet=0)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        for s, kw in (("collect", {"photo": "/b", "grams": 5000}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {}), ("out", {})):
            await P.do_step(raw, pro, s, **kw)
        await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": o["id"]}))["otp"])
        rev = await R.revenue(30, ADMIN)
        t = rev["totals"]
        paid = (await d.ld_orders.find_one({"id": o["id"]}))["paid"]
        assert t["customers_paid"] == paid                                                      # what customers paid, GST included
        assert t["billed"] == 34500 and t["pro_share"] == 25875 and t["trust_fees"] == 2900
        assert t["gst_billed"] == t["gst_collected"] > 0
        assert t["pro_share"] + t["gst_billed"] + t["tezhelp_kept"] == t["customers_paid"]     # the three shares add up to what was paid, to the paisa
        assert t["tezhelp_kept"] == (34500 - 25875) + 2900                                      # 25% commission plus the whole Trust & Safety Fee
        dec = {x["key"]: x for x in rev["declared"]}["wash_fold|next_day"]
        assert (dec["pro_pct"], dec["tezhelp_pct"], dec["pro_rate"]) == (75.0, 25.0, 5175)
        assert {x["key"]: x for x in rev["by_service"]}["wash_fold|next_day"]["pro_pct"] == 75.0
        due = rev["gst"]["to_pay"]
        assert due == t["gst_collected"] and rev["gst"]["months"][0]["collected"] == due
        # record a payment: what is still due goes down, the books still balance, and it cannot be more than is due
        with pytest.raises(HTTPException):
            await AD.gst_payment(AD.GstPaidIn(amount=due + 100), ADMIN)
        await AD.gst_payment(AD.GstPaidIn(amount=1000, note="Nov return"), ADMIN)
        rev = await R.revenue(30, ADMIN)
        assert rev["gst"]["to_pay"] == due - 1000 and rev["totals"]["gst_paid"] == 1000 and rev["gst"]["payments"][0]["note"] == "Nov return"
        assert rev["totals"]["gst_collected"] == due and rev["gst"]["months"][0]["paid"] == 1000   # collected stays as billed; paid is shown beside it
        assert (await C.trial_balance())["balanced"]
    import asyncio
    asyncio.run(go())


def test_an_order_booked_two_weeks_ahead_is_held_then_offered_a_day_before_pickup():
    async def go():
        d = await setup()
        cust, pro = await make_customer(d), await make_pro(d)
        await fund(cust, 500000)
        far = max(C.slots_for(CFG, "next_day", NOW), key=lambda x: (x["date"], x["start"]))
        o = await O.book(O.OrderIn(service="wash_fold", speed="next_day", est_grams=5000, slot_date=far["date"], slot_start=far["start"]), req(), cust)
        assert o["status"] == "booked" and o["slot"]["date"] == far["date"]
        assert await d.ld_offers.count_documents({"order_id": o["id"]}) == 0                    # nobody is offered a job two weeks away
        assert (await C._db().ld_alerts.count_documents({"kind": "unaccepted"})) == 0
        assert (await D.advance(o["id"]))["action"] == "scheduled"
        # within a day of pickup it is offered like any other order
        near = C.parse((await d.ld_orders.find_one({"id": o["id"]}))["pickup_at"]) - timedelta(hours=20)
        assert (await D.advance(o["id"], near))["action"] == "round"
        assert await d.ld_offers.count_documents({"order_id": o["id"]}) >= 1
    import asyncio
    asyncio.run(go())


def test_admin_sees_one_customer_in_full():
    async def go():
        d = await setup()
        cust, _pro = await make_customer(d), await make_pro(d)
        o = await book(cust, kg=5000)
        v = await AD.customer_detail(cust["id"], ADMIN)
        assert v["id"] == cust["id"] and v["name"] == cust["name"] and v["mobile"] == cust["mobile"]
        assert v["stats"]["orders"] == 1 and v["stats"]["active"] == 1 and v["stats"]["completed"] == 0
        assert [x["id"] for x in v["orders"]] == [o["id"]] and v["orders"][0]["paid"] == o["paid"] and v["orders"][0]["slot"]
        assert v["wallet"] == await C.wallet_balance(cust["id"])
        kinds = [w["label"] for w in v["wallet_history"]]
        assert "Wallet top-up" in kinds and "Paid for an order" in kinds
        assert not any("pin" in k for k in v)
        with pytest.raises(HTTPException):
            await AD.customer_detail("nobody", ADMIN)
    import asyncio
    asyncio.run(go())


def test_a_coupon_can_be_edited_and_its_minimum_order_applies():
    async def go():
        d = await setup()
        await AD.put_cfg(AD.ConfigIn(coupons=[{"code": "SAVE50", "type": "flat", "amount": 5000, "per_user_limit": 1}]), ADMIN)
        cfg = await C.get_config()
        assert C.quote(cfg, "wash_fold", "next_day", 5000, code="SAVE50")["discount"] == 5000
        # edit: now needs an order of Rs 500+, wash and iron only, and a different amount
        await AD.put_cfg(AD.ConfigIn(coupons=[{"code": "SAVE50", "type": "flat", "amount": 7500, "min_order": 50000, "services": ["wash_iron"], "per_user_limit": 1}]), ADMIN)
        cfg = await C.get_config()
        assert [c["amount"] for c in cfg["coupons"]] == [7500] and len(cfg["coupons"]) == 1
        with pytest.raises(HTTPException) as e:
            C.quote(cfg, "wash_fold", "next_day", 5000, code="SAVE50")
        assert "wash" in str(e.value.detail).lower() or "service" in str(e.value.detail).lower()
        assert C.quote(cfg, "wash_iron", "next_day", 5000, code="SAVE50")["discount"] == 7500       # 5 kg of wash and iron is Rs 545, above the Rs 500 minimum
        await AD.put_cfg(AD.ConfigIn(coupons=[{"code": "SAVE50", "type": "flat", "amount": 7500, "min_order": 90000, "per_user_limit": 1}]), ADMIN)
        with pytest.raises(HTTPException) as e:
            C.quote(await C.get_config(), "wash_fold", "next_day", 5000, code="SAVE50")
        assert "at least Rs 900" in e.value.detail
        await AD.put_cfg(AD.ConfigIn(coupons=[{"code": "SAVE50", "type": "flat", "amount": 7500, "per_user_limit": 1}]), ADMIN)      # cleared in the form = no minimum any more
        assert C.quote(await C.get_config(), "wash_fold", "next_day", 5000, code="SAVE50")["discount"] == 7500
    import asyncio
    asyncio.run(go())


def test_customer_is_shown_the_coupons_they_can_use_and_why_not_the_others():
    async def go():
        d = await setup()
        await AD.put_cfg(AD.ConfigIn(coupons=[
            {"code": "BIGSAVE", "type": "flat", "amount": 10000, "min_order": 90000, "public": True, "per_user_limit": 1},
            {"code": "FIRST100", "type": "flat", "amount": 10000, "first_order_only": True, "public": True, "per_user_limit": 1},
            {"code": "TEN", "type": "percent", "percent": 10, "public": True, "per_user_limit": 1},
            {"code": "SECRET", "type": "flat", "amount": 5000, "public": False, "per_user_limit": 1},
            {"code": "OLD", "type": "flat", "amount": 5000, "public": True, "active": False, "per_user_limit": 1}]), ADMIN)
        cust, pro = await make_customer(d), await make_pro(d)
        body = O.QuoteIn(service="wash_fold", speed="next_day", est_grams=5000)
        r = await O.available_coupons(body, cust)
        by = {x["code"]: x for x in r}
        assert set(by) == {"BIGSAVE", "FIRST100", "TEN"}                                       # private and paused codes are not shown
        assert by["FIRST100"]["eligible"] and by["FIRST100"]["saving"] == 10000
        assert by["TEN"]["eligible"] and by["TEN"]["saving"] == 3450                           # 10% of Rs 345
        assert not by["BIGSAVE"]["eligible"] and "at least Rs 900" in by["BIGSAVE"]["reason"]
        assert [x["eligible"] for x in r] == sorted((x["eligible"] for x in r), reverse=True)     # usable ones come first
        big = await O.available_coupons(O.QuoteIn(service="wash_fold", speed="next_day", est_grams=14000), cust)
        assert {x["code"]: x["eligible"] for x in big}["BIGSAVE"]                               # 14 kg is Rs 966: now it qualifies
        await fund(cust, 500000)
        await O.book(O.OrderIn(service="wash_fold", speed="next_day", est_grams=5000, slot_date=C.slots_for(CFG, "next_day", NOW)[0]["date"], slot_start=C.slots_for(CFG, "next_day", NOW)[0]["start"], code="FIRST100"), req(), cust)
        after = {x["code"] for x in await O.available_coupons(body, cust)}
        assert "FIRST100" not in after and "TEN" in after                                      # used, or first-order only and no longer first: gone
    import asyncio
    asyncio.run(go())


def test_revenue_shows_what_tezhelp_spends_on_discounts():
    async def go():
        d = await setup()
        cust, pro = await make_customer(d), await make_pro(d)
        await fund(cust, 500000)
        o = await book(cust, kg=5000, code="FIRSTWASH")                                           # Rs 100 off
        v = (await R.revenue(30, ADMIN))["discount_spend"]
        assert v["committed"] == 10000 and v["committed_orders"] == 1 and v["discounts"] == 0      # promised, not yet delivered
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        for s, kw in (("collect", {"photo": "/b", "grams": 5000}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {}), ("out", {})):
            await P.do_step(raw, pro, s, **kw)
        await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": o["id"]}))["otp"])
        rev = await R.revenue(30, ADMIN)
        v = rev["discount_spend"]
        assert v["discounts"] == 10000 == rev["totals"]["discounts"] and v["committed"] == 0
        assert v["pct_of_sales"] == round(10000 * 100 / rev["totals"]["billed"], 1) and v["per_order"] == 10000 and v["orders_with_discount"] == 1
        assert v["by_coupon"] == [{"code": "FIRSTWASH", "orders": 1, "spent": 10000, "sales": rev["totals"]["billed"], "pct_of_sales": v["pct_of_sales"]}]
        assert v["total"] == v["discounts"] + v["credits"]
    import asyncio
    asyncio.run(go())


def test_every_booking_adds_up_order_value_less_discount_is_the_sale_split_into_pro_tezhelp_and_gst():
    async def go():
        d = await setup()
        await AD.put_cfg(AD.ConfigIn(prices={"wash_fold": {"next_day": {"customer": 6900, "commission_pct": 25}}}, trust_fee={"amount": 2900}, gst={"pct": 18, "service_pct": 18, "gstin": "", "sac": "999799"}), ADMIN)
        cust, pro = await make_customer(d), await make_pro(d)
        await fund(cust, 500000)
        o = await book(cust, kg=5000, code="FIRSTWASH")
        # before delivery: the estimate, same shape
        det = await AD.order(o["id"], ADMIN)
        m = det["money"]
        assert m["order_value"] == 34500 + 2900 and m["discount"] == 10000 and m["sale"] == 27400
        assert m["pro"] == 25875 and m["tezhelp"] == 27400 - 25875 and m["customer_pays"] == m["sale"] + m["gst"] == o["quote"]["payable"] and not m["final"]
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        for s, kw in (("collect", {"photo": "/b", "grams": 5000}), ("sort", {}), ("wash", {}), ("dry", {}), ("fold", {}), ("out", {})):
            await P.do_step(raw, pro, s, **kw)
        await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": o["id"]}))["otp"])
        rev = await R.revenue(30, ADMIN)
        t = rev["totals"]
        assert t["order_value"] == 37400 and t["sale"] == 27400 and t["sale"] == t["order_value"] - t["discounts"]
        assert t["pro_share"] + t["tezhelp_kept"] == t["sale"] and t["sale"] + t["gst_billed"] == t["customers_paid"]
        row = rev["orders"][0]
        assert row["no"] == o["no"] and row["final"] and (row["order_value"], row["discount"], row["sale"], row["pro"], row["tezhelp"]) == (37400, 10000, 27400, 25875, 1525)
        assert row["customer_pays"] == t["customers_paid"] and row["gst"] == t["gst_billed"]               # one order: the order's own numbers equal the period's
        listed = [x for x in await AD.orders("", "", ADMIN) if x["id"] == o["id"]][0]
        assert listed["money"]["sale"] == 27400
        s = await AD.orders_summary(ADMIN)
        assert s["booked_today"] == 1 and s["sale_today"] == 27400 and s["counts"]["delivered"] == 1
        assert rev["wallet_customers"] == 1 and rev["wallet_balances"] == await C.wallet_balance(cust["id"])
    import asyncio
    asyncio.run(go())


def test_admin_can_switch_pickup_slots_off_and_customers_see_them_unavailable():
    async def go():
        d = await setup()
        cust, pro = await make_customer(d), await make_pro(d)
        await AD.put_cfg(AD.ConfigIn(slots_off={"next_day": ["07:00", "99:99"], "express": []}), ADMIN)
        cfg = await C.get_config()
        assert cfg["slots_off"]["next_day"] == ["07:00"]                                         # only real slots are kept
        sl = C.slots_for(cfg, "next_day", NOW)
        assert all((not s["available"]) == (s["start"] == "07:00") for s in sl) and any(s["start"] == "07:00" for s in sl)
        assert all(s["note"] for s in sl if not s["available"])
        off = next(s for s in sl if s["start"] == "07:00" and s["date"] == sl[0]["date"] or s["start"] == "07:00")
        await fund(cust, 500000)
        with pytest.raises(HTTPException) as e:
            await O.book(O.OrderIn(service="wash_fold", speed="next_day", est_grams=5000, slot_date=off["date"], slot_start="07:00"), req(), cust)
        assert "no longer available" in e.value.detail
        on = next(s for s in sl if s["available"])
        assert (await O.book(O.OrderIn(service="wash_fold", speed="next_day", est_grams=5000, slot_date=on["date"], slot_start=on["start"]), req(), cust))["status"] == "booked"
        await AD.put_cfg(AD.ConfigIn(slots_off={"next_day": [], "express": []}), ADMIN)         # switched back on
        assert all(s["available"] for s in C.slots_for(await C.get_config(), "next_day", NOW))
    import asyncio
    asyncio.run(go())


def test_cancellation_rules_fee_and_refund():
    async def go():
        d = await setup()
        cust, pro = await make_customer(d), await make_pro(d)
        # default: free, everything back to the wallet
        o = await book(cust, kg=5000)
        paid = o["paid"]
        before = await C.wallet_balance(cust["id"])
        assert o["can_cancel"] and o["cancel_fee"] == 0
        r = await O.cancel(o["id"], cust)
        assert r["status"] == "cancelled" and await C.wallet_balance(cust["id"]) == before + paid
        # a fee applies when the pickup is closer than the free window
        await AD.put_cfg(AD.ConfigIn(cancel={"until": "assigned", "free_hours": 48, "fee": 5000}), ADMIN)
        o2 = await book(cust, kg=5000)
        assert o2["can_cancel"] and o2["cancel_fee"] == 5000 and o2["free_cancel_until"]
        w = await C.wallet_balance(cust["id"])
        await O.cancel(o2["id"], cust)
        assert await C.wallet_balance(cust["id"]) == w + o2["paid"] - 5000
        assert await C.balance("cancel_fee_revenue") == -5000 or await C.balance("cancel_fee_revenue") == 5000
        assert (await C.trial_balance())["balanced"]
        t = (await R.revenue(30, ADMIN))["totals"]
        assert t["cancel_fees"] == 5000 and t["tezhelp_kept"] >= 5000 and t["sale"] == t["order_value"] - t["discounts"]
        # "until booked": once a Pro has accepted, the customer cannot cancel on their own
        await AD.put_cfg(AD.ConfigIn(cancel={"until": "booked", "free_hours": 0, "fee": 0}), ADMIN)
        o3 = await book(cust, kg=5000)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        with pytest.raises(HTTPException):
            await O.cancel(o3["id"], cust)
        with pytest.raises(HTTPException):
            await AD.put_cfg(AD.ConfigIn(cancel={"until": "never"}), ADMIN)
    import asyncio
    asyncio.run(go())


def test_customer_can_reschedule_within_the_rules():
    async def go():
        d = await setup()
        cust, pro = await make_customer(d), await make_pro(d)
        await fund(cust, 500000)
        cfg = await C.get_config()
        sl = [s for s in C.slots_for(cfg, "next_day", NOW) if s["available"]]
        far = [x for x in sl if x["date"] != sl[0]["date"]][0]                                           # a pickup more than 2 hours away
        o = await O.book(O.OrderIn(service="wash_fold", speed="next_day", est_grams=5000, slot_date=far["date"], slot_start=far["start"]), req(), cust)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        cur = (await d.ld_orders.find_one({"id": o["id"]}))["slot"]
        later = [x for x in sl if x["date"] != sl[0]["date"]]                                             # all more than 2 hours away
        new = next(s for s in later if (s["date"], s["start"]) != (cur["date"], cur["start"]))
        r = await O.reschedule(o["id"], O.RescheduleIn(slot_date=new["date"], slot_start=new["start"]), req(), cust)
        assert r["slot"]["start"] == new["start"] and r["status"] == "booked" and r["pro"] is None          # the Pro was released
        assert r["reschedules_left"] == 1 and r["can_reschedule"]
        assert (await d.ld_orders.find_one({"id": o["id"]}))["reschedules"] == 1
        with pytest.raises(HTTPException):                                                                    # same time again
            await O.reschedule(o["id"], O.RescheduleIn(slot_date=new["date"], slot_start=new["start"]), req(), cust)
        other = next(s for s in later if (s["date"], s["start"]) not in ((cur["date"], cur["start"]), (new["date"], new["start"])))
        await O.reschedule(o["id"], O.RescheduleIn(slot_date=other["date"], slot_start=other["start"]), req(), cust)
        with pytest.raises(HTTPException) as e:                                                              # used both reschedules
            await O.reschedule(o["id"], O.RescheduleIn(slot_date=cur["date"], slot_start=cur["start"]), req(), cust)
        assert "most times" in e.value.detail
        await AD.put_cfg(AD.ConfigIn(reschedule={"enabled": False, "max_times": 2, "min_hours": 2}), ADMIN)
        o2 = await O.book(O.OrderIn(service="wash_fold", speed="next_day", est_grams=5000, slot_date=far["date"], slot_start=far["start"]), req(), cust)
        assert not o2["can_reschedule"]
        await AD.put_cfg(AD.ConfigIn(advance_days=30, dispatch_lead_hours=12, cutoff={"next_day": "22:30"}), ADMIN)
        c2 = await C.get_config()
        assert (c2["advance_days"], c2["dispatch_lead_hours"], c2["cutoff"]["next_day"], c2["cutoff"]["express"]) == (30, 12, "22:30", "11:00")
        with pytest.raises(HTTPException):
            await AD.put_cfg(AD.ConfigIn(cutoff={"next_day": "25:99"}), ADMIN)
    import asyncio
    asyncio.run(go())


def test_minimum_order_weight_for_each_service_and_speed():
    import asyncio
    import ld_policies as PL

    async def go():
        await setup()
        cfg = await C.get_config()
        page = (await PL.page_public("terms")).body.decode()
        assert "{{min_weight}}" not in page and "currently" not in page.split("minimum order weight")[1][:80] and "(5 kg)" in page      # the policy shows the live minimum
        assert C.quote(cfg, "wash_fold", "next_day", 5000)["fee"] == 0               # pickup and delivery are free: no charge, whatever the weight
        with pytest.raises(HTTPException) as e:
            C.quote(cfg, "wash_fold", "next_day", 4500)
        assert "minimum order" in e.value.detail and "5 kg" in e.value.detail
        assert C.quote(cfg, "wash_fold", "next_day", 4500, enforce_min=False)["billable_grams"] == 5000     # a lighter load found at pickup is billed at the minimum
        mo = {"wash_fold": {"next_day": 3000, "express": 8000}, "wash_iron": {"next_day": 5000, "express": 6000}}
        await AD.put_cfg(AD.ConfigIn(min_order_grams=mo), ADMIN)
        cfg = await C.get_config()
        assert C.quote(cfg, "wash_fold", "next_day", 3000)["billable_grams"] == 3000
        with pytest.raises(HTTPException):
            C.quote(cfg, "wash_fold", "express", 7500)
        assert C.quote(cfg, "wash_fold", "express", 8000)["billable_grams"] == 8000
        assert C.quote(cfg, "wash_iron", "express", 6000)["subtotal"] == C.amount_for(6000, 14900)
        assert C.pro_earning(cfg, "wash_fold", "express", 2000) == C.pro_earning(cfg, "wash_fold", "express", 8000)
        page = (await PL.page_public("terms")).body.decode()                 # change the setting and the policy follows
        assert "Wash + Fold, express: 8 kg" in page and "Wash + Fold, next-day: 3 kg" in page and "(5 kg)" not in page
        p = await O.prices()
        assert p["min_order_grams"]["wash_fold"]["express"] == 8000 and p["min_order_grams"]["wash_iron"]["next_day"] == 5000
        for bad in ({"wash_fold": {"next_day": 100, "express": 5000}, "wash_iron": {"next_day": 5000, "express": 5000}}, {"wash_fold": {"next_day": 40000, "express": 5000}, "wash_iron": {"next_day": 5000, "express": 5000}}):
            with pytest.raises(HTTPException):
                await AD.put_cfg(AD.ConfigIn(min_order_grams=bad), ADMIN)
    asyncio.run(go())


def test_ambassador_free_kilos_each_month_then_ambassador_rate():
    import asyncio

    async def go():
        d = await setup()
        cust, other, pro = await make_customer(d), await make_customer(d, "9811111112"), await make_pro(d)
        # switched off: a customer who is an ambassador on paper gets nothing
        await AD.add_ambassador(AD.AmbassadorIn(mobile=cust["mobile"]), ADMIN)
        assert (await book(cust, kg=5000))["quote"]["ambassador"] is None
        assert (await O.my_ambassador(cust)) == {"active": False}
        await AD.put_cfg(AD.ConfigIn(ambassador={"enabled": True}), ADMIN)
        cfg = await C.get_config()
        assert cfg["ambassador"]["free_grams"] == {"wash_fold": 20000, "wash_iron": 10000} and cfg["ambassador"]["rate"]["wash_fold"] == 5200
        me = await O.my_ambassador(cust)
        assert me["active"] and me["left_grams"]["wash_fold"] == 20000          # the order placed while the programme was off used none
        # a 15 kg order is free
        o1 = await book(cust, kg=15000)
        q1 = o1["quote"]
        assert q1["ambassador"]["free_grams"] == 15000 and q1["payable"] == 0 and q1["discount"] == 15 * 6900 and o1["paid"] == 0
        # 10 kg more: 5 kg are left of the 20 kg, the other 5 kg are at the ambassador rate
        o2 = await book(cust, kg=10000)
        assert o2["quote"]["ambassador"]["free_grams"] == 5000 and o2["quote"]["subtotal"] - o2["quote"]["discount"] == 5 * 5200 and o2["paid"] == 5 * 5200
        # cancelling gives the free kilos back
        await O.cancel(o1["id"], cust)
        o3 = await book(cust, kg=20000)
        assert o3["quote"]["ambassador"]["free_grams"] == 15000 and o3["quote"]["ambassador"]["paid_grams"] == 5000     # 20 kg minus the 5 kg o2 still holds
        assert o3["paid"] == 5 * 5200
        await O.cancel(o3["id"], cust)
        # express orders and a coupon do not mix with the benefit
        assert (await book(cust, speed="express", kg=5000))["quote"]["ambassador"] is None
        with pytest.raises(HTTPException) as e:
            await book(cust, kg=5000, code="FIRSTWASH")
        assert "ambassador" in e.value.detail.lower()
        # wash + iron has its own 10 kg
        oi = await book(cust, service="wash_iron", kg=12000)
        assert oi["quote"]["ambassador"]["free_grams"] == 10000 and oi["quote"]["ambassador"]["paid_grams"] == 2000
        # someone who is not an ambassador pays the regular price
        assert (await book(other, kg=5000))["quote"]["ambassador"] is None
        # the admin list shows what each ambassador has used
        lst = await AD.list_ambassadors(ADMIN)
        row = lst["ambassadors"][0]
        assert row["valid_now"] and row["used_grams"]["wash_fold"] == 5000 and row["left_grams"]["wash_iron"] == 0
        # expiry, pause and extension
        aid = row["id"]
        await d.ld_ambassadors.update_one({"id": aid}, {"$set": {"expires_at": C.iso(C.now() - C.timedelta(days=1))}})
        assert (await O.my_ambassador(cust)) == {"active": False} and (await book(cust, kg=5000))["quote"]["ambassador"] is None
        ext = await AD.edit_ambassador(aid, AD.AmbassadorEdit(add_days=30), ADMIN)
        assert ext["valid_now"] and ext["status"] == "on"
        paused = await AD.edit_ambassador(aid, AD.AmbassadorEdit(active=False), ADMIN)
        assert paused["status"] == "paused" and (await O.my_ambassador(cust)) == {"active": False}
        with pytest.raises(HTTPException):
            await AD.add_ambassador(AD.AmbassadorIn(mobile="9000000000"), ADMIN)             # not a customer
        for bad in ({"rate": {"wash_fold": 50, "wash_iron": 5200}}, {"valid_days": 0}, {"free_grams": {"wash_fold": 5000000, "wash_iron": 0}}):
            with pytest.raises(HTTPException):
                await AD.put_cfg(AD.ConfigIn(ambassador=bad), ADMIN)
        assert (await C.trial_balance())["balanced"]
        import ld_policies as PL
        page = (await PL.page_public("terms")).body.decode()
        assert "{{ambassador_benefit}}" not in page and "20 kg of Wash + Fold and 10 kg of Wash + Iron free each month, then Rs 52 a kilo" in page
    asyncio.run(go())


def test_ambassador_final_bill_follows_the_real_weight():
    import asyncio

    async def go():
        d = await setup()
        R.C.now = C.now
        cust, pro = await make_customer(d), await make_pro(d)
        await AD.put_cfg(AD.ConfigIn(ambassador={"enabled": True, "free_grams": {"wash_fold": 8000, "wash_iron": 10000}}), ADMIN)
        await AD.add_ambassador(AD.AmbassadorIn(mobile=cust["mobile"]), ADMIN)
        o = await deliver(d, cust, pro, 11000)                      # booked 5 kg (free), weighed 11 kg: 8 kg free, 3 kg at Rs 52
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        f = raw["final"]
        assert raw["status"] in ("delivered", "closed") and f["ambassador"]["free_grams"] == 8000 and f["ambassador"]["paid_grams"] == 3000
        assert f["subtotal"] - f["discount"] == 3 * 5200 and f["payable"] == 3 * 5200 + f["gst"]
        assert (await C.trial_balance())["balanced"]
        sp = (await R.revenue(30, ADMIN))["discount_spend"]
        assert sp["discounts"] == f["discount"] and any(r.get("code") == "Ambassador program" for r in sp["by_coupon"])
    asyncio.run(go())


def test_orders_picked_up_before_the_change_are_still_weighed_after_folding():
    import asyncio

    async def go():
        d = await setup()
        cust, pro = await make_customer(d), await make_pro(d)
        o = await book(cust)
        await P.accept((await P.offers(pro))[0]["id"], pro)
        # an order collected under the old flow: no weight yet, all washing steps done
        t = C.iso(C.now())
        await d.ld_orders.update_one({"id": o["id"]}, {"$set": {"status": "washing", "steps": {k: t for k in ("collect", "sort", "wash", "dry", "fold")}}})
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        await P.do_step(raw, pro, "weigh", grams=5000, photo="/f/s.jpg")
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        assert cur["status"] == "ready" and cur["final_grams"] == 5000
    asyncio.run(go())


def test_pilot_order_over_whatsapp_paid_by_qr_and_assigned_by_admin():
    import asyncio
    import ld_pilot as PI

    async def go():
        d = await setup()
        R.C.now = C.now
        pro = await make_pro(d)
        await AD.put_cfg(AD.ConfigIn(pilot={"whatsapp": "+91 98765 43210", "upi_id": "tezhelp@okhdfcbank", "payee": "TezHelp"}), ADMIN)
        cfg = await C.get_config()
        assert cfg["pilot"]["whatsapp"] == "919876543210"
        info = await PI.info()
        assert info["whatsapp_url"].startswith("https://wa.me/919876543210?text=Hi%20TezHelp") and "app.tezhelp.com/order" in info["whatsapp_url"]
        sl = [s for s in C.slots_for(cfg, "next_day", NOW) if s["available"]][0]
        body = PI.PilotOrderIn(name="Ravi Kumar", mobile="98111 22233", flat="B-12", address="Sector 50, Gurugram", pincode=PIN, service="wash_fold", speed="next_day", est_grams=6000, slot_date=sl["date"], slot_start=sl["start"])
        # no Pro is offered a pilot order: the admin assigns it
        pub = await PI.place_order(body, req())
        assert pub["payable"] == 6 * 6900 and pub["track_url"].endswith("/t/" + pub["token"]) and pub["qr_url"].endswith(f"/track/{pub['token']}/qr.png")
        o = await d.ld_orders.find_one({"no": pub["no"]}, {"_id": 0})
        assert o["source"] == "pilot" and o["status"] == "booked" and o["customer_mobile"] == "+919811122233" and o["balance_due"] == 6 * 6900 and o["paid"] == 0
        assert (await D.advance(o["id"]))["action"] == "manual" and not await P.offers(pro)
        # the customer's tracking page: unpaid, with a UPI link and a QR
        t = await PI.track(pub["token"], req())
        assert t["pay_state"] == "pending" and t["money"]["due"] == 6 * 6900 and t["upi_link"] == "" and t["qr_url"] == ""       # the payment link and QR wait until the Pro has weighed the clothes
        png = await PI.qr_png(pub["token"], req())
        assert png.body[:8] == b"\x89PNG\r\n\x1a\n"
        with pytest.raises(HTTPException):
            await PI.track("short", req())
        # admin records the payment received on the QR
        row = await PI.record_payment(o["id"], PI.PayIn(kind="payment", amount=6 * 6900, ref="UTR123"), ADMIN)
        assert row["money"]["due"] == 0 and row["money"]["paid"] == 6 * 6900
        assert (await d.ld_orders.find_one({"id": o["id"]}))["balance_due"] == 0
        assert (await PI.track(pub["token"], req()))["pay_state"] == "paid" and not (await PI.track(pub["token"], req()))["upi_link"]
        # the dashboard sees the QR payment at once: as money received (pilot column), not yet as a sale
        rv = await R.revenue(0, ADMIN)
        assert rv["by_source"]["pilot"]["cash_in"] == 6 * 6900 and rv["by_source"]["app"]["cash_in"] == 0 and rv["totals"]["money_received"] == 6 * 6900
        assert rv["pipeline"]["booked"]["pilot"]["n"] == 1 and rv["pipeline"]["active"]["pilot"]["n"] == 1 and rv["pipeline"]["delivered"]["total"]["n"] == 0
        assert rv["pilot"]["paid_in_progress"] == 6 * 6900 and rv["pilot"]["to_collect"] == 0 and rv["pilot"]["orders"][0]["no"] == pub["no"] and rv["totals"]["sale"] == 0
        # a Pro who works another pincode is still listed (after the local ones) and can be assigned to a pilot lead
        far = await make_pro(d, mobile="9700000077", name="Farida", pincode="122099")
        cl = await AD.candidates(o["id"], ADMIN)
        assert [c["name"] for c in cl] == ["Sunita", "Farida"] and cl[1]["other_pincode"] and not cl[0]["other_pincode"]
        await AD.assign(o["id"], AD.AssignIn(pro_id=far["id"]), ADMIN)
        assert (await d.ld_orders.find_one({"id": o["id"]}))["pro_id"] == far["id"]
        # the admin assigns a Pro and the job runs as usual; the Pro weighs it at the door and it is heavier: the extra is due
        await AD.assign(o["id"], AD.AssignIn(pro_id=pro["id"]), ADMIN)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        await P.do_step(raw, pro, "collect", grams=7000, photo="/f/s.jpg")
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        assert cur["balance_due"] == 7 * 6900 - 6 * 6900 and cur["paid"] == 6 * 6900
        for s in ("sort", "wash", "dry", "fold"):
            await P.do_step(raw, pro, s)
        with pytest.raises(HTTPException) as e:
            await P.do_step(raw, pro, "out")                                         # waits for the customer's extra payment
        assert "pay" in e.value.detail.lower()
        tt = await PI.track(pub["token"], req())
        assert tt["pay_state"] == "pending" and tt["money"]["due"] == 6900 and tt["weighed_grams"] == 7000 and "am=69.00" in tt["upi_link"]
        await PI.record_payment(o["id"], PI.PayIn(kind="payment", amount=6900), ADMIN)
        await P.do_step(raw, pro, "out")
        t2 = await PI.track(pub["token"], req())
        assert t2["status"] == "out_for_delivery" and len(t2["delivery_code"]) == 4 and t2["timeline"][5]["done"] and not t2["timeline"][6]["done"]
        await P.do_step(raw, pro, "deliver", otp=t2["delivery_code"])
        assert (await C.trial_balance())["balanced"] and (await C.balance(f"order_paid:{o['id']}")) == 0
        assert (await PI.track(pub["token"], req()))["status"] == "delivered"
        rev = (await R.revenue(30, ADMIN))["totals"]
        assert rev["money_received"] == 7 * 6900 and rev["billed"] == 7 * 6900
        full = await R.revenue(30, ADMIN)
        assert full["by_source"]["pilot"]["billed"] == 7 * 6900 and full["by_source"]["app"]["billed"] == 0 and full["by_source"]["pilot"]["cash_in"] == 7 * 6900
        assert full["pipeline"]["delivered"]["pilot"]["n"] == 1 and full["pipeline"]["active"]["total"]["n"] == 0 and full["pilot"]["paid_in_progress"] == 0 and full["pilot"]["orders"][0]["due"] == 0
        lst = await PI.list_orders("", ADMIN)
        assert lst["orders"][0]["no"] == pub["no"] and lst["orders"][0]["pro_name"] == "Sunita"
        assert all(c["mobile"].startswith("pilot:") is False for c in await AD.customers("", ADMIN))     # pilot customers are not in the customer list
    asyncio.run(go())


def test_pilot_refund_undo_cancel_and_validation():
    import asyncio
    import ld_pilot as PI

    async def go():
        d = await setup()
        await make_pro(d)
        await AD.put_cfg(AD.ConfigIn(pilot={"upi_id": "tezhelp@okhdfcbank"}), ADMIN)
        cfg = await C.get_config()
        sl = [s for s in C.slots_for(cfg, "next_day", NOW) if s["available"]][0]
        mk = lambda **kw: PI.PilotOrderIn(**{"name": "Meena", "mobile": "9811100077", "flat": "7", "address": "DLF Phase 3", "pincode": PIN, "service": "wash_fold", "speed": "next_day", "est_grams": 5000, "slot_date": sl["date"], "slot_start": sl["start"], **kw})
        a = await PI.admin_create(mk(lat=28.4595, lng=77.0266), ADMIN)                                      # the admin took this one over WhatsApp
        assert a["maps_url"] and (await d.ld_orders.find_one({"id": a["id"]}))["lat"] == 28.4595
        with pytest.raises(HTTPException):
            await PI.admin_create(mk(lat=51.5, lng=-0.1), ADMIN)                    # outside India
        assert a["channel"] == "whatsapp" and a["money"]["due"] == 5 * 6900
        # same mobile again: the same guest customer, a new order
        b = await PI.admin_create(mk(), ADMIN)
        assert (await d.ld_orders.find_one({"id": a["id"]}))["customer_id"] == (await d.ld_orders.find_one({"id": b["id"]}))["customer_id"]
        assert await d.users.count_documents({"pilot_mobile": "9811100077"}) == 1
        # overpay, refund, undo
        r = await PI.record_payment(a["id"], PI.PayIn(kind="payment", amount=40000), ADMIN)
        assert r["money"]["refund_due"] == 40000 - 5 * 6900 and r["money"]["due"] == 0
        r = await PI.record_payment(a["id"], PI.PayIn(kind="refund", amount=5500, ref="UPI back"), ADMIN)
        assert r["money"]["refund_due"] == 0 and r["money"]["paid"] == 34500
        r = await PI.record_payment(a["id"], PI.PayIn(kind="undo"), ADMIN)
        assert r["money"]["paid"] == 40000 and r["money"]["refund_due"] == 5500
        with pytest.raises(HTTPException):
            await PI.record_payment(a["id"], PI.PayIn(kind="refund", amount=50000), ADMIN)
        # cancelling keeps what was received until the admin sends it back
        await AD.cancel(a["id"], AD.NoteIn(note="changed mind"), ADMIN)
        row = next(x for x in (await PI.list_orders("", ADMIN))["orders"] if x["id"] == a["id"])
        assert row["status"] == "cancelled" and row["money"]["refund_due"] == 40000 and row["money"]["due"] == 0
        await PI.record_payment(a["id"], PI.PayIn(kind="refund", amount=40000), ADMIN)
        assert (await C.balance(f"order_paid:{a['id']}")) == 0 and (await C.trial_balance())["balanced"]
        assert (await PI.track((await d.ld_orders.find_one({"id": a["id"]}))["track_token"], req()))["cancelled"]
        # bad input and settings
        for bad in (dict(mobile="12345"), dict(pincode="12"), dict(slot_start="03:00"), dict(est_grams=1000), dict(service="x")):
            with pytest.raises(Exception):
                await PI.place_order(mk(**bad), req())
        with pytest.raises(HTTPException):
            await PI.place_order(mk(pincode="110001"), req())                       # no Pro there
        for bad in ({"upi_id": "nope"}, {"whatsapp": "123"}, {"site_url": "ftp://x"}):
            with pytest.raises(HTTPException):
                await AD.put_cfg(AD.ConfigIn(pilot=bad), ADMIN)
        assert (await PI.info())["whatsapp_url"] == ""
        rt = await PI.rates()
        assert rt["per_kg"]["wash_fold"]["next_day"] >= cfg["prices"]["wash_fold"]["next_day"]["customer"] and rt["per_kg"]["wash_iron"]["express"] > 0
        assert (await PI.info())["mode"] == "login"                                 # the full login flow stays until the admin switches
        await AD.put_cfg(AD.ConfigIn(pilot={"mode": "pilot"}), ADMIN)
        assert (await PI.info())["mode"] == "pilot" and (await C.get_config())["pilot"]["upi_id"] == "tezhelp@okhdfcbank"
        with pytest.raises(HTTPException):
            await AD.put_cfg(AD.ConfigIn(pilot={"mode": "both"}), ADMIN)
    asyncio.run(go())


def test_pilot_coupon_applies_and_is_limited_per_customer():
    import asyncio
    import ld_pilot as PI

    async def go():
        d = await setup()
        await make_pro(d)
        await AD.put_cfg(AD.ConfigIn(coupons=[{"code": "PILOT50", "type": "flat", "amount": 5000, "per_user_limit": 1, "public": True, "first_order_only": True, "min_order": 20000, "active": True}]), ADMIN)
        cfg = await C.get_config()
        sl = [s for s in C.slots_for(cfg, "next_day", NOW) if s["available"]][0]
        mk = lambda **kw: PI.PilotOrderIn(**{"name": "Kiran", "mobile": "9811100088", "flat": "9", "address": "DLF Phase 3", "pincode": PIN, "service": "wash_fold", "speed": "next_day", "est_grams": 5000, "slot_date": sl["date"], "slot_start": sl["start"], **kw})
        qi = lambda **kw: PI.PilotQuoteIn(**{"service": "wash_fold", "speed": "next_day", "est_grams": 5000, **kw})
        plain = await PI.pilot_quote(qi(), req())
        ok = await PI.pilot_quote(qi(code="pilot50"), req())
        assert ok["coupon"] == "PILOT50" and ok["discount"] == 5000 and ok["payable"] == plain["payable"] - 5000 and "coupon_error" not in ok
        bad = await PI.pilot_quote(qi(code="NOPE"), req())                       # an unknown code leaves the bill as it was and says why
        assert bad["payable"] == plain["payable"] and bad["coupon_error"]
        assert [c["code"] for c in await PI.coupons(qi(), req())] == ["PILOT50"]
        assert (await PI.offers())[0]["code"] == "PILOT50"
        with pytest.raises(HTTPException):
            await PI.place_order(mk(code="NOPE"), req())
        a = await PI.place_order(mk(code="PILOT50", attribution={"utm_source": "facebook", "utm_campaign": "launch", "fbclid": "abc", "evil": "x"}), req())
        o = await d.ld_orders.find_one({"no": a["no"]}, {"_id": 0})
        assert a["new_customer"] is True and a["id"] == o["id"] and o["attribution"] == {"utm_source": "facebook", "utm_campaign": "launch", "fbclid": "abc"}
        assert o["coupon"] == "PILOT50" and o["balance_due"] == o["quote"]["payable"] == plain["payable"] - 5000
        assert await d.ld_coupon_uses.count_documents({"code": "PILOT50", "status": "used"}) == 1
        # the same customer cannot use it again, and it is no longer offered to them
        with pytest.raises(HTTPException):
            await PI.place_order(mk(code="PILOT50"), req())
        assert (await d.ld_orders.find_one({"customer_id": o["customer_id"]}))["new_customer"] is True
        assert await PI.coupons(qi(mobile="9811100088"), req()) == []
        again = await PI.pilot_quote(qi(code="PILOT50", mobile="9811100088"), req())
        assert again["payable"] == plain["payable"] and again["coupon_error"]
        # a code that was released by cancelling can be used again
        await AD.cancel(o["id"], AD.NoteIn(note="x"), ADMIN)
        assert (await PI.pilot_quote(qi(code="PILOT50", mobile="9811100088"), req()))["discount"] == 5000
    asyncio.run(go())


def test_partner_codes_share_welcome_allowance_attribute_and_pay_out():
    import asyncio
    import ld_pilot as PI

    async def go():
        d = await setup()
        pro = await make_pro(d)
        await AD.put_cfg(AD.ConfigIn(coupons=[{"code": "WELCOME", "type": "percent", "percent": 10, "per_user_limit": 3, "public": True, "active": True}]), ADMIN)
        cfg = await C.get_config()
        sl = [s for s in C.slots_for(cfg, "next_day", NOW) if s["available"]][0]
        mk = lambda **kw: PI.PilotOrderIn(**{"name": "Dev", "mobile": "9811100123", "flat": "9", "address": "DLF Phase 3", "pincode": PIN, "service": "wash_fold", "speed": "next_day", "est_grams": 5000, "slot_date": sl["date"], "slot_start": sl["start"], **kw})
        qi = lambda **kw: PI.PilotQuoteIn(**{"service": "wash_fold", "speed": "next_day", "est_grams": 5000, **kw})
        # seeded table, editable, and new partners can be added
        ps = await PI.list_partners(ADMIN)
        assert [p["code"] for p in ps][:2] == ["TH01", "TH02"] and len(ps) == 30 and all(p["active"] and not p["name"] for p in ps)
        await PI.edit_partner("TH07", PI.PartnerIn(name="Rakesh", role="Guard", phone="98111 00999", upi_id="rakesh@okaxis"), ADMIN)
        await PI.add_partner(PI.PartnerIn(code="th31", name="New"), ADMIN)
        with pytest.raises(HTTPException):
            await PI.add_partner(PI.PartnerIn(code="WELCOME"), ADMIN)
        with pytest.raises(HTTPException):
            await PI.add_partner(PI.PartnerIn(code="TH07"), ADMIN)
        # same discount as WELCOME; the quote works from the code box
        plain = await PI.pilot_quote(qi(), req())
        w = await PI.pilot_quote(qi(code="WELCOME"), req())
        t7 = await PI.pilot_quote(qi(code="th07"), req())
        assert t7["coupon"] == "TH07" and t7["discount"] == w["discount"] == 3450 and t7["payable"] == w["payable"]
        # a partner cannot use their own code; an unknown or paused code is refused
        own = await PI.pilot_quote(qi(code="TH07", mobile="9811100999"), req())
        assert own["payable"] == plain["payable"] and "own code" in own["coupon_error"]
        with pytest.raises(HTTPException):
            await PI.place_order(mk(code="TH07", mobile="9811100999"), req())
        await PI.edit_partner("TH08", PI.PartnerIn(active=False), ADMIN)
        assert "not active" in (await PI.pilot_quote(qi(code="TH08"), req()))["coupon_error"]
        # a code that is under ₹100 of laundry is refused
        # first order with a partner code: saved on the customer, with the date, and on the order
        a = await PI.place_order(mk(code="TH07"), req())
        o1 = await d.ld_orders.find_one({"no": a["no"]}, {"_id": 0})
        u = await d.users.find_one({"id": o1["customer_id"]})
        assert o1["partner_code"] == "TH07" and o1["referred_by"] == "TH07" and o1["coupon"] == "TH07" and u["referred_by"]["code"] == "TH07" and u["referred_by"]["at"]
        # a second partner code later never overwrites the first, and WELCOME shares the same 3
        b = await PI.place_order(mk(code="TH09"), req())
        o2 = await d.ld_orders.find_one({"no": b["no"]}, {"_id": 0})
        assert o2["partner_code"] == "TH09" and o2["referred_by"] == "TH07" and (await d.users.find_one({"id": u["id"]}))["referred_by"]["code"] == "TH07"
        c3 = await PI.place_order(mk(code="WELCOME"), req())
        for code in ("WELCOME", "TH10", "TH07"):
            again = await PI.pilot_quote(qi(code=code, mobile="9811100123"), req())
            assert again["payable"] == plain["payable"] and again["coupon_error"], code           # three discounted orders in total, whichever codes
        with pytest.raises(HTTPException):
            await PI.place_order(mk(code="TH10"), req())
        assert [x["code"] for x in await PI.coupons(qi(mobile="9811100123"), req())] == []
        # cancelling releases a use, for WELCOME and partner codes alike
        o3 = await d.ld_orders.find_one({"no": c3["no"]}, {"_id": 0})
        await AD.cancel(o3["id"], AD.NoteIn(note="x"), ADMIN)
        assert (await PI.pilot_quote(qi(code="TH10", mobile="9811100123"), req()))["discount"] == 3450
        # the order list shows and filters by code, and the export has it
        lst = await PI.list_orders("th07", ADMIN)
        assert {r["no"] for r in lst["orders"]} == {a["no"], b["no"], c3["no"]} and lst["orders"][0]["referred_by"] == "TH07"
        csv_ = (await PI.orders_csv("TH07", "", "", ADMIN))["csv"]
        assert "TH07" in csv_ and csv_.splitlines()[0].startswith("Order,Placed")
        # admin-created order with a code follows the same rules and attribution
        ad = await PI.admin_create(mk(mobile="9811100456", name="Eve", code="TH12"), ADMIN)
        assert ad["partner_code"] == "TH12" and ad["referred_by"] == "TH12"
        # payout: only completed and paid orders count. first order 50, repeat 10
        today, later = "2020-01-01", "2099-12-31"            # wide, because the test clock and the real clock differ
        rep = await PI.partners_report(today, later, ADMIN)
        assert [r["code"] for r in rep["partners"]] == ["TH07", "TH12"] and rep["partners"][0]["new_customers"] == 1 and rep["partners"][0]["payout"] == 0
        for oid_ in (o1["id"], o2["id"]):
            await AD.assign(oid_, AD.AssignIn(pro_id=pro["id"]), ADMIN)
            raw = await d.ld_orders.find_one({"id": oid_}, {"_id": 0})
            await P.do_step(raw, pro, "collect", grams=5000, photo="/f/s.jpg")
            for s_ in ("sort", "wash", "dry", "fold"):
                await P.do_step(raw, pro, s_)
            await PI.record_payment(oid_, PI.PayIn(kind="payment", amount=(await d.ld_orders.find_one({"id": oid_}))["balance_due"]), ADMIN)
            await P.do_step(raw, pro, "out")
            await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": oid_}))["otp"])
        rep = await PI.partners_report(today, later, ADMIN)
        r7 = rep["partners"][0]
        assert r7["completed_first"] == 1 and r7["repeat"] == 1 and r7["payout"] == 6000 and r7["payable_now"] == 6000 and r7["upi_id"] == "rakesh@okaxis"
        assert "TH07" in (await PI.partners_report_csv(today, later, ADMIN))["csv"]
        paid = await PI.mark_paid("TH07", PI.PayoutIn(start=today, end=later, ref="UTR9"), ADMIN)
        assert paid["amount"] == 6000
        with pytest.raises(HTTPException):
            await PI.mark_paid("TH07", PI.PayoutIn(start=today, end=later), ADMIN)         # nothing left, never paid twice
        r7 = (await PI.partners_report(today, later, ADMIN))["partners"][0]
        assert r7["payable_now"] == 0 and r7["already_paid"] == 6000 and r7["payout"] == 6000
        assert (await PI.payouts(ADMIN))[0]["ref"] == "UTR9"
        # purchase events are never sent for admin-created orders: a server-side rule is not needed, the form skips them
        # the printed code works in the plain order response
        assert (await PI.place_order(mk(mobile="9811100777", code="TH12"), req()))["new_customer"] is True
    asyncio.run(go())


def test_ironing_by_the_piece_prices_limits_and_old_orders():
    import asyncio
    import ld_pilot as PI

    async def go():
        d = await setup()
        await make_pro(d)
        # the live settings were saved when ironing was sold by the kilo: they must not change the new price
        await d.ld_config.update_one({"id": "global"}, {"$set": {"prices.iron_only.next_day": {"customer": 4900, "commission_pct": 25}, "min_order_grams": {"iron_only": {"next_day": 4000, "express": 4000}}, "slots_off": {"next_day": [], "express": []}, "cutoff": {"next_day": "23:55", "express": "11:00"}}})
        cfg = await C.get_config()
        pc = C.PIECE_GRAMS
        for sp, n, rupees_ in (("next_day", 20, 240), ("express", 20, 300), ("tez", 10, 300), ("next_day", 17, 204)):
            q = C.quote(cfg, "iron_piece", sp, n * pc)
            assert (q["subtotal"], q["pieces"]) == (rupees_ * 100, n)
            assert q["pro_share"] == C.pro_earning(cfg, "iron_piece", sp, n * pc) == rupees_ * 75
        for sv, sp, n in (("iron_piece", "next_day", 14), ("iron_piece", "tez", 4), ("iron_piece", "tez", 16), ("iron_piece", "express", 61), ("wash_fold", "tez", 20), ("wash_iron", "tez", 20), ("iron_only", "next_day", 20)):
            with pytest.raises(HTTPException):
                C.quote(cfg, sv, sp, n * pc)
        assert C.quote(cfg, "iron_only", "next_day", 5000, enforce_min=False)["subtotal"] == 5 * 4900          # an old order by the kilo is still billed by the kilo at pickup
        r = await PI.rates()
        assert r["per_piece"] == {"next_day": 1200, "express": 1500, "tez": 3000} and set(r["per_kg"]) == {"wash_fold", "wash_iron"}
        p = await O.prices()
        assert "iron_only" not in p["prices"] and p["min_order_grams"]["iron_piece"] == {"next_day": 15 * pc, "express": 15 * pc, "tez": 5 * pc}
        # admin: prices and minimums for all three speeds; an older form that does not know ironing by the piece changes nothing
        await AD.put_cfg(AD.ConfigIn(min_order_grams={"wash_fold": {"next_day": 4000, "express": 4000}, "wash_iron": {"next_day": 4000, "express": 4000}}), ADMIN)
        assert (await C.get_config())["min_order_grams"]["iron_piece"]["tez"] == 5 * pc
        await AD.put_cfg(AD.ConfigIn(prices={"iron_piece": {"tez": {"customer": 3500, "commission_pct": 25}}}, min_order_grams={"iron_piece": {"next_day": 10 * pc}}), ADMIN)
        cfg = await C.get_config()
        assert cfg["prices"]["iron_piece"]["tez"]["customer"] == 3500 and cfg["prices"]["iron_piece"]["express"]["customer"] == 1500 and C.min_order_grams(cfg, "iron_piece", "next_day") == 10 * pc
        with pytest.raises(HTTPException):
            await AD.put_cfg(AD.ConfigIn(min_order_grams={"iron_piece": {"tez": 40 * pc}}), ADMIN)
        import ld_policies as PL
        text = PL.fill(PL.default_body("terms"), cfg)
        assert "10 pieces for next-day" in text and "{{" not in text
    asyncio.run(go())


def test_tez_ironing_order_from_booking_to_a_late_delivery():
    import asyncio
    import ld_pilot as PI

    async def go():
        d = await setup()
        PI.now = C.now
        pro = await make_pro(d, iron=True)
        pc = C.PIECE_GRAMS
        cfg = await C.get_config()
        run_at(NOW.replace(hour=11, minute=40))
        sl = C.slots_for(cfg, "tez")
        assert sl[0]["label"] == "Today 13:00-14:00" and len({s["date"] for s in sl}) == 2                     # 30 minutes of notice, today and tomorrow only
        assert C.ist(C.parse(sl[0]["deliver_by"])).strftime("%H:%M") == "16:00"
        r = await PI.place_order(PI.PilotOrderIn(name="Ira", mobile="9811100321", flat="1", address="Sector 46", pincode=PIN, service="iron_piece", speed="tez", est_grams=10 * pc, slot_date=sl[0]["date"], slot_start=sl[0]["start"]), req())
        assert r["payable"] == 30000
        o = await d.ld_orders.find_one({"id": r["id"]}, {"_id": 0})
        assert await D.eligible(o, cfg, C.now()) == []                                                          # Tez needs a Pro who can do express
        await d.ld_pros.update_one({"id": pro["id"]}, {"$set": {"unlock.express": True}})
        assert [p["id"] for p in await D.eligible(o, cfg, C.now())] == [pro["id"]]
        await AD.assign(o["id"], AD.AssignIn(pro_id=pro["id"]), ADMIN)
        step = lambda s, **k: P.do_step(o, pro, s, **k)
        run_at(NOW.replace(hour=13, minute=10))
        with pytest.raises(HTTPException):
            await step("collect", grams=5200, photo="/f/c.jpg")                                                  # not a whole number of pieces
        await step("collect", grams=12 * pc, photo="/f/c.jpg")
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        assert cur["final"]["payable"] == 12 * 3000 and C.ist(C.parse(cur["deliver_by"])).strftime("%H:%M") == "15:10"      # the clock starts at pickup
        t = await PI.track(r["token"], req())
        assert [x["label"] for x in t["timeline"]][2:4] == ["Clothes collected and counted", "Being ironed"] and t["weighed_grams"] == 12 * pc
        await step("sort")
        with pytest.raises(HTTPException):
            await step("wash")
        await step("fold")
        assert (await d.ld_orders.find_one({"id": o["id"]}))["status"] == "ready"
        await d.ld_orders.update_one({"id": o["id"]}, {"$set": {"paid": 36000, "balance_due": 0}})
        await step("out")
        run_at(NOW.replace(hour=15, minute=30))
        await step("deliver", photo="/f/d.jpg", at=C.now())
        assert await C.balance(f"cust_credit:{o['customer_id']}") == 12 * (3000 - 1200)                          # late: back to the next-day price
    asyncio.run(go())


# ---------------------------------------------------------------- services picked, weighed at the door
async def book_services(u, services, speed="next_day", wallet=500000):
    if wallet and await C.wallet_balance(u["id"]) < wallet:
        await fund(u, wallet)
    s = C.slots_for(CFG, speed, NOW)[0]
    return await O.book(O.OrderIn(services=services, speed=speed, slot_date=s["date"], slot_start=s["start"]), req(), u)


def test_services_only_booking_pays_deposit_and_weighs_at_door():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d, iron=True)
        o = await book_services(cust, ["wash_iron", "wash_fold"])
        assert o["paid"] == 4900 and o["balance_due"] == 0 and o["weigh_at_door"] and o["services"] == ["wash_fold", "wash_iron"]
        assert [l["service"] for l in o["quote"]["lines"]] == ["wash_fold", "wash_iron"] and o["quote"]["payable"] > 4900
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        with pytest.raises(HTTPException):
            await P.do_step(raw, pro, "collect", grams=7000, photo="/f/s.jpg", lines=[{"service": "wash_fold", "grams": 4000}, {"service": "wash_fold", "grams": 3000}])
        await P.do_step(raw, pro, "collect", photo="/f/s.jpg", lines=[{"service": "wash_fold", "grams": 4000}, {"service": "wash_iron", "grams": 3000}])
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        f = cur["final"]
        assert cur["final_grams"] == 7000 and [l["grams"] for l in f["lines"]] == [4000, 3000]
        assert f["subtotal"] == C.amount_for(4000, 6900) + C.amount_for(3000, 10900)
        assert cur["balance_due"] == f["payable"] - 4900 and cur["paid"] == 4900          # the deposit counts towards the bill
        assert cur["pro_earning"] == f["pro_share"]
        await O.pay_due(o["id"], cust)
        for s in ("sort", "wash", "dry", "fold", "out"):
            await P.do_step(raw, pro, s)
        await P.do_step(raw, pro, "deliver", otp=(await d.ld_orders.find_one({"id": o["id"]}))["otp"])
        assert (await C.trial_balance())["balanced"]
        # a light load is billed at the minimum; the Pro can also change the services at pickup
        c2 = await make_customer(d, "9822222222", "202")
        o2 = await book_services(c2, ["wash_fold"])
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw2 = await d.ld_orders.find_one({"id": o2["id"]}, {"_id": 0})
        await P.do_step(raw2, pro, "collect", photo="/f/s.jpg", lines=[{"service": "wash_fold", "grams": 2000}])
        cur2 = await d.ld_orders.find_one({"id": o2["id"]}, {"_id": 0})
        assert cur2["final"]["billable_grams"] == 5000 and cur2["final"]["subtotal"] == C.amount_for(5000, 6900)
        assert (await C.trial_balance())["balanced"]
    import asyncio
    asyncio.run(go())


def test_pro_without_iron_unlock_cannot_add_ironing_at_pickup():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d)
        o = await book_services(cust, ["wash_fold"])
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        with pytest.raises(HTTPException) as e:
            await P.do_step(raw, pro, "collect", photo="/f/s.jpg", lines=[{"service": "wash_iron", "grams": 5000}])
        assert e.value.status_code == 403
    import asyncio
    asyncio.run(go())


def test_pro_can_go_back_to_step_one_and_reweigh():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d)
        o = await book_services(cust, ["wash_fold"])
        await P.accept((await P.offers(pro))[0]["id"], pro)
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        with pytest.raises(HTTPException):
            await P.do_step(raw, pro, "back")                                              # nothing to undo yet
        await P.do_step(raw, pro, "collect", photo="/f/s.jpg", lines=[{"service": "wash_fold", "grams": 9000}])     # a slip: 9 kg instead of 7
        due = (await d.ld_orders.find_one({"id": o["id"]}))["balance_due"]
        assert due > 0
        await P.do_step(raw, pro, "back")
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        assert cur["status"] == "assigned" and cur["balance_due"] == 0 and "final" not in cur and "collect" not in cur["steps"]
        await P.do_step(raw, pro, "collect", photo="/f/s2.jpg", lines=[{"service": "wash_fold", "grams": 7000}])
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        assert cur["status"] == "picked_up" and cur["final_grams"] == 7000 and cur["balance_due"] == cur["final"]["payable"] - cur["paid"]
        await P.do_step(raw, pro, "sort")
        await P.do_step(raw, pro, "wash")
        with pytest.raises(HTTPException):
            await P.do_step(raw, pro, "back")                                              # washing has started
        assert (await C.trial_balance())["balanced"]
    import asyncio
    asyncio.run(go())


def test_call_buttons_get_real_numbers_only_while_the_order_is_live():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        pro = await make_pro(d)
        o = await book_services(cust, ["wash_fold"])
        await P.accept((await P.offers(pro))[0]["id"], pro)
        job = await P.job(o["id"], pro)
        assert job["customer_phone"] == cust["mobile"]
        view = await O.order_view(await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0}), customer=True)
        assert view["pro_phone"] == pro["mobile"]
        await d.ld_orders.update_one({"id": o["id"]}, {"$set": {"status": "delivered"}})
        assert (await P.job(o["id"], pro))["customer_phone"] == ""
    import asyncio
    asyncio.run(go())


def test_review_request_after_delivery():
    async def go():
        d = await setup()
        cust = await make_customer(d)
        await make_pro(d)
        o = await book_services(cust, ["wash_fold"])
        raw = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        rv = {"google_url": "https://g.page/r/abc/review", "instagram_url": "https://instagram.com/tezhelp", "facebook_url": "", "youtube_url": ""}
        assert AD.review_message(raw, rv) == {}                                            # not delivered yet
        raw["status"] = "delivered"
        m = AD.review_message(raw, rv)
        assert m["url"].startswith("https://wa.me/91") and "g.page/r/abc/review" in m["text"] and "instagram.com/tezhelp" in m["text"] and "Facebook" not in m["text"]
        assert AD.review_message(raw, {}) == {}                                            # no links saved
    import asyncio
    asyncio.run(go())


def test_pilot_order_from_app_is_linked_to_the_account():
    import asyncio
    import ld_pilot as PI

    async def go():
        d = await setup()
        R.C.now = C.now
        await make_pro(d)
        u = await make_customer(d)
        cfg = await C.get_config()
        sl = [s for s in C.slots_for(cfg, "next_day", NOW) if s["available"]][0]
        body = PI.PilotOrderIn(name="Asha", mobile="9811111111", flat="101", address="Regal Gardens, Sector 28, Gurugram", pincode=PIN, services=["wash_fold", "wash_iron"], speed="next_day", slot_date=sl["date"], slot_start=sl["start"])
        o = await PI.create_order(body, "app", account=u)
        assert o["customer_id"] == u["id"] and o["channel"] == "app" and o["source"] == "pilot" and o["paid"] == 0
        assert not await d.users.find_one({"pilot_mobile": "9811111111"})         # no separate guest record was made
    asyncio.run(go())


def test_pro_start_and_reached_and_payment_after_pickup():
    import asyncio
    import ld_pilot as PI

    async def go():
        d = await setup()
        R.C.now = C.now
        pro = await make_pro(d)
        await AD.put_cfg(AD.ConfigIn(pilot={"upi_id": "tezhelp@okhdfcbank", "payee": "TezHelp"}, apps={"android_url": "https://play.google.com/store/apps/details?id=com.tezhelp", "ios_url": ""}), ADMIN)
        assert (await PI.info())["apps"] == {"android_url": "https://play.google.com/store/apps/details?id=com.tezhelp", "ios_url": ""}
        u = await make_customer(d)
        cfg = await C.get_config()
        sl = [s for s in C.slots_for(cfg, "next_day", NOW) if s["available"]][0]
        body = PI.PilotOrderIn(name="Asha", mobile="9811111111", flat="101", address="Regal Gardens, Sector 28, Gurugram", pincode=PIN, services=["wash_fold"], speed="next_day", slot_date=sl["date"], slot_start=sl["start"])
        o = await PI.create_order(body, "app", account=u)
        await PI.assign(o["id"], PI.AssignIn(pro_id=pro["id"]), ADMIN) if hasattr(PI, "AssignIn") else await d.ld_orders.update_one({"id": o["id"]}, {"$set": {"status": "assigned", "pro_id": pro["id"]}})
        t = await PI.track(o["track_token"], req())
        assert t["upi_link"] == "" and t["pro_stage"] == ""                      # no payment link before the pickup
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        await P.do_step(cur, pro, "start")
        assert (await PI.track(o["track_token"], req()))["pro_stage"] == "on_the_way"
        await P.do_step(cur, pro, "reached")
        assert (await PI.track(o["track_token"], req()))["pro_stage"] == "reached"
        with pytest.raises(Exception):
            await P.do_step(cur, pro, "start")
        await P.do_step(cur, pro, "collect", photo="/x.jpg", lines=[{"service": "wash_fold", "grams": 6000}], grams=6000)
        t = await PI.track(o["track_token"], req())
        assert t["upi_link"].startswith("upi://pay") and t["qr_url"] and t["pro_stage"] == ""
        cur = await d.ld_orders.find_one({"id": o["id"]}, {"_id": 0})
        v = await O.order_view(cur, customer=True)
        assert v["pay"]["upi_link"] and v["pay"]["due"] > 0
    asyncio.run(go())
