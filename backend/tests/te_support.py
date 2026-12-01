"""Test support for Tez: an in-memory async Mongo, seeded TezHelp-shaped data, and a scripted LLM.

No network, no API key, no running server. The LLM is scripted, so these tests prove the guarantees enforced in code
(tools, lifecycle, grounding guard, isolation, audit), not how the live model phrases things.
"""
from __future__ import annotations

import os
from datetime import timedelta

for k, v in {"MONGO_URL": "mongodb://localhost:27017", "DB_NAME": "te_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

from mongomock_motor import AsyncMongoMockClient  # noqa: E402

from te.agent.llm import LLMResponse, LLMUnavailable  # noqa: E402,F401
from te.common import now  # noqa: E402
from te.principal import Principal  # noqa: E402
from te.runtime import TeSettings, build_runtime  # noqa: E402

TODAY = "2026-11-29"
U1, U2, U3, ADMIN = "u-aarav", "u-neha", "u-rohan", "u-admin"
H1, H2, H3A, H3B = "h-aarav", "h-neha", "h-rohan-1", "h-rohan-2"
SVC_BATH, SVC_KITCHEN = "svc-bath", "svc-kitchen"


def text(t: str) -> list[dict]:
    return [{"type": "text", "text": t}]


def tool(name: str, inp: dict, id: str = "tu1") -> list[dict]:
    return [{"type": "tool_use", "id": id, "name": name, "input": inp}]


class ScriptedLLM:
    """Plays back a list of responses; an item may be a list of content blocks, an Exception, or a callable(system, messages)."""

    def __init__(self, *script):
        self.script, self.calls = list(script), []

    async def create(self, *, system, messages, tools):
        self.calls.append({"system": system, "messages": [dict(m) for m in messages], "tools": tools})
        if not self.script:
            raise AssertionError("ScriptedLLM ran out of responses")
        item = self.script.pop(0)
        if callable(item):
            item = item(system, messages)
        if isinstance(item, Exception):
            raise item
        return LLMResponse(item, "tool_use" if any(b["type"] == "tool_use" for b in item) else "end_turn")


class FakeGateway:
    def __init__(self, accept=True):
        self.accept, self.tickets = accept, []

    async def submit(self, ticket):
        from te.ops import SubmitResult
        self.tickets.append(ticket)
        return SubmitResult(self.accept, ticket["ticket_key"] if self.accept else None, "queued" if self.accept else "ops down")


async def seed(db):
    ts = now().isoformat()
    for uid, name, role in [(U1, "Aarav Mehta", "customer"), (U2, "Neha Kapoor", "customer"), (U3, "Rohan Das", "customer"),
                            (ADMIN, "Ops Admin", "admin")]:
        await db.users.insert_one({"id": uid, "name": name, "mobile": "+91" + str(abs(hash(uid)))[:10], "role": role,
                                   "status": "active", "session_version": 0, "created_at": ts})
    hh = lambda hid, uid, name, **kw: {"id": hid, "user_id": uid, "name": name, "flat": "4B", "society": "Green Residency",  # noqa: E731
                                       "address": "", "locality": "Vasant Vihar", "city": "Gurugram", "pincode": "122001",
                                       "access_instructions": "Use the service lift; call the guard first", "bathrooms": 3,
                                       "preferences": "Mornings, eco-friendly products", "created_at": ts, **kw}
    await db.households.insert_many([hh(H1, U1, "Vasant Vihar flat"), hh(H2, U2, "Home", bathrooms=2, access_instructions="",
                                                                      preferences=""),
                                     hh(H3A, U3, "Noida flat"), hh(H3B, U3, "Parents' home", society="Civil Lines")])
    await db.services.insert_many([
        {"id": SVC_BATH, "name": "Bathroom Care", "category": "Bathroom", "description": "Professional bathroom care",
         "price": 338, "gst_rate": 18, "duration_mins": 60, "unit_label": "per bathroom", "active": True, "sort": 1,
         "includes": ["Scrubbing", "Disinfecting"]},
        {"id": SVC_KITCHEN, "name": "Kitchen Care", "category": "Kitchen", "description": "Coming soon", "active": False,
         "coming_soon": True, "sort": 2}])
    await db.bookings.insert_many([
        {"id": "b1", "code": "TZ-1001", "user_id": U1, "household_id": H1, "service_name": "Bathroom Care", "date": "2026-08-14",
         "slot": "10:00", "status": "completed", "payment_status": "paid"},
        {"id": "b2", "code": "TZ-1002", "user_id": U1, "household_id": H1, "service_name": "Bathroom Care", "date": "2026-12-05",
         "slot": "12:00", "status": "confirmed", "payment_status": "paid"},
        {"id": "b3", "code": "TZ-9999", "user_id": U2, "household_id": H2, "service_name": "Bathroom Care", "date": "2026-09-01",
         "slot": "10:00", "status": "completed", "payment_status": "paid"}])


async def fake_availability(service, days=None):
    return [{"date": "2026-12-05", "slots": [{"time": "10:00", "remaining": 2}, {"time": "12:00", "remaining": 1}]},
            {"date": "2026-12-06", "slots": [{"time": "08:00", "remaining": 3}]}]


class Env:
    """Handle on a fully wired Tez runtime plus recorded side effects."""

    def __init__(self, db, rt, llm, gateway, notified):
        self.db, self.rt, self.llm, self.gateway, self.notified = db, rt, llm, gateway, notified
        self.u1, self.u2, self.u3 = Principal(U1, "customer", "Aarav Mehta"), Principal(U2, "customer"), Principal(U3, "customer")
        self.ops = Principal(ADMIN, "operations", "Ops Admin")

    def script(self, *items):
        """Replace the scripted LLM and rebuild the orchestrator around it."""
        from te.agent.orchestrator import Orchestrator
        self.llm = ScriptedLLM(*items)
        self.rt.orchestrator = Orchestrator(llm=self.llm, registry=self.rt.registry, store=self.rt.store, homes=self.rt.homes,
                                            audit=self.rt.audit, max_iterations=8)
        return self.llm

    async def say(self, principal, msg, **kw):
        return await self.rt.orchestrator.run_turn(principal, text=msg, customer_name=principal.name, **kw)

    async def tool(self, principal, name, args, conv="c1", last="msg"):
        return await self.rt.registry.execute(name, args, principal=principal, conversation_id=conv, last_user_message=last)


async def make_env(*, accept_ops=True, membership=None, searcher=None) -> Env:
    db = AsyncMongoMockClient()["tezhelp_test"]
    await seed(db)
    notified: list[tuple] = []

    async def notify_fn(user_id, ntype, title, body, link="", push=True, dedupe=None):
        if dedupe and any(n[5] == dedupe for n in notified):
            return
        notified.append((user_id, ntype, title, body, link, dedupe))

    async def membership_fn(uid):
        return membership

    gateway = FakeGateway(accept_ops)
    rt = build_runtime(db, TeSettings(anthropic_api_key=""), notify_fn=notify_fn, availability_fn=fake_availability,
                       membership_fn=membership_fn, today_fn=lambda: TODAY, gateway=gateway, searcher=searcher)
    from te.runtime import ensure_indexes
    await ensure_indexes(db)
    env = Env(db, rt, None, gateway, notified)
    env.script()
    return env
