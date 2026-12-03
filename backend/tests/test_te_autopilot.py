"""Tez memory and autopilot: standing mandate, covered-only booking, limits, nudges."""
import pytest
from datetime import date, datetime, timedelta, timezone

from tests.te_support import make_env, U1, U2, SVC_BATH  # noqa: F401
from te.autopilot import Autopilot, IST
from te.common import now
from te.memory import MemoryService
from te.principal import Principal

pytestmark = pytest.mark.asyncio


class Notifier:
    def __init__(self):
        self.sent = []

    async def notify(self, user_id, title, body, request_id=None, ntype="booking_update", dedupe=None):
        if dedupe and any(s[3] == dedupe for s in self.sent):
            return
        self.sent.append((user_id, title, body, dedupe))


def today():
    return datetime.now(IST).date()


async def setup(covered=True, slots_hour="10:00", remaining=4):
    env = await make_env()
    db = env.db
    created = []

    async def overview(uid):
        return {"membership": {"household_id": "h-aarav", "days_left": 20},
                "coverage": [{"service_id": SVC_BATH, "name": "Bathroom Care", "covered_units_per_visit": 2, "visits_remaining": remaining}]}

    async def quote(uid, body):
        return {"covered": covered, "total": 0 if covered else 499}

    async def slot_free(sid, d, slot):
        return True

    async def create(uid, body):
        b = {"id": f"b{len(created)+1}", "user_id": uid, "service_id": body["service_id"], "date": body["date"], "slot": body["slot"], "status": "confirmed"}
        created.append(b)
        await db.bookings.insert_one(dict(b))
        return {"booking": b, "payment": None}

    async def avail(svc, days, member=False):
        return [{"date": (today() + timedelta(days=i)).isoformat(), "slots": [{"time": slots_hour, "remaining": 2}, {"time": "17:00", "remaining": 1}]} for i in range(1, 8)]

    class B:
        pass
    b = B(); b.overview, b.quote, b.slot_free, b.create = overview, quote, slot_free, create
    n = Notifier()
    ap = Autopilot(db, b, avail, env.rt.audit, n)
    return env, ap, n, created


async def test_off_by_default_does_nothing():
    env, ap, n, created = await setup()
    assert (await ap.run_once())["booked"] == 0 and not created


async def test_books_covered_visit_on_preferred_day_and_window():
    env, ap, n, created = await setup()
    want = (today() + timedelta(days=3)).weekday()
    await ap.set(U1, enabled=True, preferred_days=[want], preferred_window="morning")
    assert (await ap.run_once())["booked"] == 1
    assert len(created) == 1 and date.fromisoformat(created[0]["date"]).weekday() == want and created[0]["slot"] == "10:00"
    assert n.sent and n.sent[0][0] == U1 and "Tez booked" in n.sent[0][1]
    assert (await ap.activity(U1))[0]["kind"] == "booked"
    assert await env.db.audit_logs.find_one({"action": "te.autopilot.book", "details.outcome": "ok"})
    assert (await ap.run_once())["booked"] == 0 and len(created) == 1          # once per day, and a visit is now upcoming


async def test_never_books_something_that_costs_money():
    env, ap, n, created = await setup(covered=False)
    await ap.set(U1, enabled=True)
    assert (await ap.run_once())["booked"] == 0 and not created
    assert (await ap.activity(U1))[0]["kind"] == "skipped"


async def test_paused_and_admin_switch_stop_it():
    env, ap, n, created = await setup()
    await ap.set(U1, enabled=True, paused=True)
    assert (await ap.run_once())["booked"] == 0
    await ap.set(U1, paused=False)
    await env.db.settings.update_one({"id": "global"}, {"$set": {"te_autopilot_enabled": False}}, upsert=True)
    assert (await ap.run_once())["booked"] == 0 and not created
    await env.db.settings.update_one({"id": "global"}, {"$set": {"te_autopilot_enabled": True}})
    assert (await ap.run_once())["booked"] == 1


async def test_weekly_cap():
    env, ap, n, created = await setup()
    await ap.set(U1, enabled=True, max_per_week=1)
    await ap.run_once()
    await env.db.te_autopilot_log.update_many({}, {"$set": {"at": now() - timedelta(days=1)}})   # a day later
    await env.db.bookings.delete_many({})
    assert (await ap.run_once())["booked"] == 0 and len(created) == 1


async def test_nothing_due_when_not_yet_time():
    env, ap, n, created = await setup()
    await env.db.bookings.insert_one({"user_id": U1, "service_id": SVC_BATH, "date": today().isoformat(), "status": "completed"})
    await ap.set(U1, enabled=True)
    assert (await ap.run_once())["booked"] == 0                              # last visit today, next due in ~5 days (> 3-day lead)


async def test_mandate_validation():
    env, ap, n, created = await setup()
    from te.common import DomainError
    for bad in ({"preferred_days": [9]}, {"preferred_window": "midnight"}, {"max_per_week": 0}):
        with pytest.raises(DomainError):
            await ap.set(U1, **bad)


async def test_quote_nudge_once():
    env, ap, n, created = await setup()
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat().replace("+00:00", "Z")
    await env.db.te_requests.insert_one({"_id": "REQ-NUDGE001", "customer_id": U1, "category": "geyser_repair", "status": "quote_pending", "approval": None, "provider": None})
    await env.db.vendor_leads.insert_one({"id": "L1", "request_id": "REQ-NUDGE001", "vendor_id": "v", "status": "quoted", "quote": {"amount_inr": 900, "at": old}})
    assert await ap.nudge_quotes() == 1
    await ap.nudge_quotes()
    assert len([s for s in n.sent if "waiting" in s[1]]) == 1


async def test_memory_is_private_bounded_and_fed_to_the_prompt():
    env = await make_env()
    mem = MemoryService(env.db)
    a, b = Principal.from_user({"id": U1, "role": "customer"}, as_customer=True), Principal.from_user({"id": U2, "role": "customer"}, as_customer=True)
    await mem.remember(a, key="Preferred time", value="Saturday mornings", kind="preference")
    await mem.remember(a, key="preferred time", value="Sunday mornings", kind="preference")       # same key updates
    assert [f["value"] for f in await mem.list(a)] == ["Sunday mornings"] and await mem.list(b) == []
    assert "Sunday mornings" in await mem.prompt_block(a) and await mem.prompt_block(b) == ""
    await mem.forget(a, "preferred time")
    assert await mem.list(a) == []
    from te.common import DomainError
    with pytest.raises(DomainError):
        await mem.remember(a, key="x", value="y")


async def test_tez_tools_memory_and_status_but_no_way_to_change_the_mandate():
    env = await make_env()
    out = await env.tool(env.u1, "remember_fact", {"key": "gate access", "value": "Guard has the key", "kind": "access"})
    assert out["ok"]
    out = await env.tool(env.u1, "forget_fact", {"key": "gate access"})
    assert out["ok"]
    names = set(env.rt.registry.names())
    assert not any("mandate" in n or "set_autopilot" in n or "enable_autopilot" in n for n in names)
