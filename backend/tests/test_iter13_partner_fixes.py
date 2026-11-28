# Iteration 13: retest of iteration-12 partner fixes — strict step order, reschedule re-check (customer + admin),
# reassign guards, admin status -> progress sync, free booking create returns partner, partner detail filters cancelled jobs.
# Run: cd /app/backend && python -m pytest tests/test_iter13_partner_fixes.py -n0 -p no:randomly -v
import random
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests

from tests.test_iter6_razorpay_autopay import API, DB, login

BATH = "e3a5dc22-08e1-4280-adc8-8a8b280d487f"
RAVI = "201e3d8a-92ea-4fe0-9b8a-7716a82e9824"
MEMBER_HH = "3109334e-6780-441f-9c23-97b0388271a2"
IST = timezone(timedelta(hours=5, minutes=30))
TODAY = datetime.now(IST).date()
D = [(TODAY + timedelta(days=i)).isoformat() for i in range(8)]
WEEK = {str(d): {"on": True, "start": "08:00", "end": "20:00"} for d in range(7)}
S = {"bookings": [], "partners": []}


def pbody(name, mob, **kw):
    b = {"name": name, "mobile": mob, "pin": None, "photo_url": "", "categories": ["Bathroom"], "weekly": WEEK, "leave_dates": [], "active": True}
    b.update(kw)
    return b


def new_partner(name):
    mob = f"90000{random.randint(10000, 99999)}"
    r = requests.post(f"{API}/admin/partners", json=pbody(name, mob, pin="1357"), headers=S["admin"])
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    S["partners"].append(pid)
    S.setdefault("mob", {})[pid] = mob
    return pid


def update_partner(pid, **kw):
    r = requests.put(f"{API}/admin/partners/{pid}", json=pbody("TEST_P", S["mob"][pid], **kw), headers=S["admin"])
    assert r.status_code == 200, r.text


def book(who="member", day=None, slot="10:00", confirm=True):
    hh = MEMBER_HH if who == "member" else S["tester_hh"]
    r = requests.post(f"{API}/bookings", json={"service_id": BATH, "household_id": hh, "date": day or D[2], "slot": slot,
                                               "idempotency_key": "TEST_" + uuid.uuid4().hex, "notes": "TEST_ iter13"}, headers=S[who])
    assert r.status_code == 200, r.text
    b = r.json()["booking"]
    S["bookings"].append(b["id"])
    if confirm and b["status"] == "pending_payment":
        DB.bookings.update_one({"id": b["id"]}, {"$set": {"status": "confirmed"}})  # TEST booking: skip payment
    return b


def admin_patch(bid, **kw):
    return requests.patch(f"{API}/admin/bookings/{bid}", json=kw, headers=S["admin"])


def assign_to(bid, pid):
    r = admin_patch(bid, assigned_to=pid)
    assert r.status_code == 200 and r.json()["assigned_to"] == pid, r.text


def get_b(bid):
    return DB.bookings.find_one({"id": bid}, {"_id": 0})


def notes(pid, title, since):
    return list(DB.notifications.find({"user_id": pid, "title": title, "created_at": {"$gte": since}}))


def now_iso():
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture(scope="module", autouse=True)
def setup_cleanup():
    S["admin"] = login("9028489568", "3070")
    S["member"] = login("+12015550142", "1234")
    S["tester"] = login("tester@example.com", "1111")
    S["tester_hh"] = requests.post(f"{API}/households", json={"name": "TEST_iter13", "flat": "T-1", "society": "TEST_Society", "locality": "TEST_Loc"},
                                   headers=S["tester"]).json()["id"]
    S["A"] = new_partner("TEST_Partner A13")
    S["B"] = new_partner("TEST_Partner B13")
    S["Atok"] = login(S["mob"][S["A"]], "1357")
    yield
    for bid in S["bookings"]:
        DB.bookings.delete_one({"id": bid})
        DB.notifications.delete_many({"link": f"/bookings/{bid}"})
    for pid in S["partners"]:
        DB.notifications.delete_many({"user_id": pid})
        DB.sessions.delete_many({"user_id": pid}) if "sessions" in DB.list_collection_names() else None
        DB.users.delete_one({"id": pid, "role": "partner", "name": {"$regex": "^TEST_"}})
    DB.households.delete_one({"id": S["tester_hh"]})
    DB.users.update_one({"id": RAVI}, {"$set": {"partner.online": True}})


# ---------- free booking create returns assigned partner
def test_free_booking_create_includes_partner():
    b = book("member", day=D[2], slot="12:00", confirm=False)
    S["free_bid"] = b["id"]
    if b["status"] != "confirmed":
        pytest.skip(f"member has no covered visit left (status {b['status']})")
    assert b.get("assigned_to"), f"create response missing assigned partner: {b.get('assigned_to')!r}"
    assert b.get("assigned_name") and b.get("progress") == "assigned"


# ---------- strict next-step order
def test_strict_step_order():
    b = book("tester", day=D[2], slot="14:00")
    assign_to(b["id"], S["A"])
    DB.bookings.update_one({"id": b["id"]}, {"$set": {"date": D[0]}})
    url, h = f"{API}/partner/jobs/{b['id']}/progress", S["Atok"]
    for step in ("completed", "started"):
        r = requests.post(url, json={"step": step}, headers=h)
        assert r.status_code == 400 and r.json()["detail"] == "Please complete the previous step first", (step, r.text)
    assert requests.post(url, json={"step": "on_the_way"}, headers=h).status_code == 200
    r = requests.post(url, json={"step": "on_the_way"}, headers=h)
    assert r.status_code == 400 and "already done" in r.json()["detail"]
    r = requests.post(url, json={"step": "completed"}, headers=h)
    assert r.status_code == 400 and "previous step" in r.json()["detail"]
    assert requests.post(url, json={"step": "started"}, headers=h).json()["status"] == "in_progress"
    j = requests.post(url, json={"step": "completed"}, headers=h).json()
    assert j["status"] == "completed" and j["progress"] == "completed"
    S["completed_bid"] = b["id"]


# ---------- customer reschedule re-check
def test_customer_reschedule_keeps_free_partner():
    b = book("member", day=D[2], slot="16:00")
    S["rb"] = b["id"]
    assign_to(b["id"], S["A"])
    t = now_iso()
    r = requests.post(f"{API}/bookings/{b['id']}/reschedule", json={"date": D[3], "slot": "16:00"}, headers=S["member"])
    assert r.status_code == 200, r.text
    assert get_b(b["id"])["assigned_to"] == S["A"]
    assert notes(S["A"], "Job rescheduled", t), "kept partner not notified about new time"


@pytest.mark.parametrize("reason", ["leave", "offline", "hours", "busy"])
def test_customer_reschedule_repicks(reason):
    bid = S["rb"]
    assign_to(bid, S["A"])
    target = (D[4 + ["leave", "offline", "hours", "busy"].index(reason)], "10:00")
    other = None
    if reason == "leave":
        update_partner(S["A"], leave_dates=[target[0]])
    elif reason == "offline":
        assert requests.put(f"{API}/partner/online", json={"online": False}, headers=S["Atok"]).status_code == 200
    elif reason == "hours":
        update_partner(S["A"], weekly={str(d): {"on": True, "start": "14:00", "end": "20:00"} for d in range(7)})
    else:
        other = book("tester", day=target[0], slot="10:00")
        assign_to(other["id"], S["A"])
    t = now_iso()
    try:
        r = requests.post(f"{API}/bookings/{bid}/reschedule", json={"date": target[0], "slot": target[1]}, headers=S["member"])
        assert r.status_code == 200, r.text
        nb = get_b(bid)
        assert nb["date"] == target[0] and nb["assigned_to"] != S["A"], f"{reason}: still assigned to unavailable partner"
        assert notes(S["A"], "Job reassigned", t), f"{reason}: old partner not told"
        if nb["assigned_to"]:
            assert notes(nb["assigned_to"], "New job assigned", t), "new partner not notified"
            assert nb["progress"] == "assigned"
    finally:
        update_partner(S["A"])
        requests.put(f"{API}/partner/online", json={"online": True}, headers=S["Atok"])
        if other:
            admin_patch(other["id"], status="cancelled")


# ---------- admin reschedule (PATCH date/slot)
def test_admin_reschedule_keeps_then_repicks():
    bid = S["rb"]
    assign_to(bid, S["A"])
    t = now_iso()
    r = admin_patch(bid, date=D[3], slot="12:00")
    assert r.status_code == 200, r.text
    assert r.json()["assigned_to"] == S["A"], "admin PATCH response should reflect kept partner"
    assert notes(S["A"], "Job rescheduled", t)
    update_partner(S["A"], leave_dates=[D[5]])
    try:
        t = now_iso()
        r = admin_patch(bid, date=D[5], slot="12:00")
        assert r.status_code == 200, r.text
        assert get_b(bid)["assigned_to"] != S["A"]
        assert r.json()["assigned_to"] != S["A"], "admin PATCH response returns stale partner (recheck runs after read?)"
        assert notes(S["A"], "Job reassigned", t)
    finally:
        update_partner(S["A"])


# ---------- reassign guards
@pytest.mark.parametrize("status", ["completed", "cancelled", "in_progress", "pending_payment"])
def test_reassign_blocked_on_non_confirmed(status):
    b = book("tester", day=D[6], slot="16:00", confirm=status != "pending_payment")
    if status == "pending_payment":
        assert b["status"] == "pending_payment" and not b.get("assigned_to"), "unpaid booking was auto-assigned"
    else:
        DB.bookings.update_one({"id": b["id"]}, {"$set": {"status": status}})
    t = now_iso()
    r = admin_patch(b["id"], assigned_to=S["B"])
    assert r.status_code == 400, f"{status}: {r.status_code} {r.text}"
    assert not get_b(b["id"]).get("assigned_to")
    assert not notes(S["B"], "New job assigned", t), "partner notified for a non-open booking"
    admin_patch(b["id"], status="cancelled") if status != "cancelled" else None


# ---------- admin status buttons sync progress; partner detail filters cancelled
def test_admin_status_syncs_progress_and_detail_filter():
    b = book("tester", day=D[7], slot="12:00")
    assign_to(b["id"], S["B"])
    r = admin_patch(b["id"], status="in_progress")
    assert r.status_code == 200 and r.json()["progress"] == "started", r.text
    r = admin_patch(b["id"], status="completed")
    assert r.status_code == 200 and r.json()["progress"] == "completed", r.text
    jobs = requests.get(f"{API}/admin/partners/{S['B']}", headers=S["admin"]).json()["jobs"]
    assert any(j["id"] == b["id"] for j in jobs)
    c = book("tester", day=D[7], slot="16:00")
    assign_to(c["id"], S["B"])
    assert admin_patch(c["id"], status="cancelled").status_code == 200
    e = book("tester", day=D[7], slot="18:00")
    assign_to(e["id"], S["B"])
    DB.bookings.update_one({"id": e["id"]}, {"$set": {"status": "expired"}})
    ids = {j["id"] for j in requests.get(f"{API}/admin/partners/{S['B']}", headers=S["admin"]).json()["jobs"]}
    assert c["id"] not in ids and e["id"] not in ids
    assert all(j["status"] in ("confirmed", "in_progress", "completed") for j in requests.get(f"{API}/admin/partners/{RAVI}", headers=S["admin"]).json()["jobs"])
