"""Checklists freeze per day and need a check-in and photos where asked; tickets run open to closed with a 4 hour clock and hidden costs."""
import asyncio
import os
from datetime import date, datetime, timedelta

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "ct_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import b2b as B
import b2b_attendance as A
import b2b_checklist as CL
import b2b_tickets as T
import core

ADMIN = {"id": "a1", "name": "Admin", "role": "admin"}
ME = {"id": "p0", "name": "Meena", "role": "partner"}
MON = "2026-12-07"
clock = {"now": datetime(2026, 12, 7, 10, 0, tzinfo=core.IST)}


class Up:
    filename = "p.jpg"


async def fake_store(file, owner, shape):
    return {"id": "f1", "url": "/api/files/f1"}


async def setup():
    d = AsyncMongoMockClient()["ct_test"]
    for m in (core, B, A, CL, T):
        m.db = d
    for m in (A, CL, T):
        m.ist_now = lambda: clock["now"]
        m.today_ist = lambda: date.fromisoformat(MON)
        m.store_image = fake_store
    clock["now"] = datetime(2026, 12, 7, 10, 0, tzinfo=core.IST)
    for i, n in enumerate(["Meena", "Ravi"]):
        await d.users.insert_one({"id": f"p{i}", "name": n, "mobile": f"98000000{i:02d}", "role": "partner", "status": "active", "partner": {"type": "human"}})
    await d.users.insert_one({"id": "a1", "name": "Admin", "mobile": "9999999999", "role": "admin", "status": "active"})
    await d.b2b_clients.insert_one({"id": "c1", "name": "Acme", "status": "active"})
    await d.b2b_sites.insert_one({"id": "s1", "client_id": "c1", "name": "3rd floor", "status": "active", "shift": {"days": [0, 1, 2, 3, 4, 5], "start": "09:00", "end": "13:00"},
                                  "staff": [{"partner_id": "p0", "role": "cleaner", "since": "2026-12-01T00:00:00"}]})
    await d.b2b_sites.insert_one({"id": "s2", "client_id": "c1", "name": "Other floor", "status": "active", "shift": {"days": [0], "start": "09:00", "end": "13:00"}, "staff": []})
    return d


def run(c):
    return asyncio.run(c)


def test_template_validation_and_frozen_runs():
    async def go():
        d = await setup()
        with pytest.raises(Exception):
            CL.TemplateIn(items=[CL.Item(title="x")])
        with pytest.raises(Exception):
            CL.Item(title="Sweep", days=[9])
        t = await CL.save_template("s1", CL.TemplateIn(items=[CL.Item(title="Sweep floors", area="Floors"), CL.Item(title="Washrooms", area="Washrooms", photo_required=True), CL.Item(title="Saturday deep clean", days=[5])]), ADMIN)
        assert len(t["items"]) == 3 and all(i["id"] for i in t["items"])
        with pytest.raises(HTTPException):
            await CL.save_template("nope", CL.TemplateIn(items=[]), ADMIN)
        shifts = await CL.my_checklists(ME)                                  # shift exists but not checked in yet
        assert len(shifts) == 1 and shifts[0]["total"] == 2 and shifts[0]["can_tick"] is False       # Saturday item is not on a Monday
        rid = shifts[0]["id"]
        await CL.save_template("s1", CL.TemplateIn(items=[CL.Item(title="Brand new task")]), ADMIN)
        again = await CL.my_checklists(ME)
        assert again[0]["total"] == 2 and again[0]["items"][0]["title"] == "Sweep floors"          # today's run is not rewritten
        assert (await CL.ensure_run("s2", MON)) is None                                              # no template, no run
        assert rid == again[0]["id"]
    run(go())


def test_tick_rules_and_admin_view():
    async def go():
        d = await setup()
        await CL.save_template("s1", CL.TemplateIn(items=[CL.Item(title="Sweep floors"), CL.Item(title="Washrooms", photo_required=True)]), ADMIN)
        r = (await CL.my_checklists(ME))[0]
        rid, t1, t2 = r["id"], r["items"][0]["task_id"], r["items"][1]["task_id"]
        with pytest.raises(HTTPException) as e:
            await CL.tick(rid, t1, True, "", None, ME)
        assert e.value.status_code == 403                                                           # not checked in
        await d.b2b_attendance.update_one({"partner_id": "p0", "date": MON}, {"$set": {"status": "checked_in"}})
        out = await CL.tick(rid, t1, True, "all done", None, ME)
        assert out["done"] == 1 and out["pct"] == 50 and out["items"][0]["done_by_name"] == "Meena"
        with pytest.raises(HTTPException) as e:
            await CL.tick(rid, t2, True, "", None, ME)
        assert e.value.status_code == 400 and "photo" in e.value.detail
        out = await CL.tick(rid, t2, True, "", Up(), ME)
        assert out["pct"] == 100 and out["items"][1]["photo_url"] == "/api/files/f1"
        out = await CL.tick(rid, t1, False, "", None, ME)
        assert out["done"] == 1 and out["items"][0]["done"] is False
        with pytest.raises(HTTPException) as e:
            await CL.tick(rid, t1, True, "", None, {"id": "p1", "name": "Ravi", "role": "partner"})
        assert e.value.status_code == 403                                                           # not on this site
        v = await CL.day_view(MON, ADMIN)
        assert v["total"] == 2 and v["done"] == 1 and v["runs"][0]["site_name"] == "3rd floor"
    run(go())


def test_ticket_life_cycle_sla_and_privacy():
    async def go():
        d = await setup()
        t = await T.create_ticket(T.TicketIn(client_id="c1", site_id="s1", title="Pantry tap leaking", category="plumbing", priority="urgent", reported_by="Mrs Rao"), ADMIN)
        assert t["ticket_no"] == "TK-0001" and t["status"] == "open" and t["overdue"] is False
        with pytest.raises(HTTPException):
            await T.create_ticket(T.TicketIn(client_id="c1", site_id="s_wrong", title="Broken light"), ADMIN)
        clock["now"] += timedelta(hours=5)
        assert (await T.get_ticket(t["id"], ADMIN))["overdue"] is True
        assert (await T.list_tickets("active", None, ADMIN))["counts"]["overdue"] == 1
        with pytest.raises(HTTPException):
            await T.update_ticket(t["id"], T.TicketPatch(status="assigned"), ADMIN)                  # nobody chosen
        a = await T.update_ticket(t["id"], T.TicketPatch(assign_to="p0"), ADMIN)
        assert a["status"] == "assigned" and a["assigned_name"] == "Meena" and a["overdue"] is False
        assert await d.notifications.count_documents({"user_id": "p0"}) == 1
        mine = await T.my_tickets(ME)
        assert len(mine) == 1 and "cost" not in mine[0] and "history" not in mine[0]
        await T.start(t["id"], ME)
        with pytest.raises(HTTPException):
            await T.start(t["id"], ME)
        with pytest.raises(HTTPException) as e:
            await T.resolve(t["id"], "x", Up(), ME)
        assert e.value.status_code == 400
        r = await T.resolve(t["id"], "Replaced washer", Up(), ME)
        assert r["status"] == "resolved" and r["photos"][0]["kind"] == "after" and "cost" not in r
        assert await d.notifications.count_documents({"user_id": "a1"}) == 1
        c = await T.update_ticket(t["id"], T.TicketPatch(status="closed", cost=150, billable=True), ADMIN)
        assert c["status"] == "closed" and c["cost"] == 150 and c["billable"] is True and c["closed_at"]
        with pytest.raises(HTTPException):
            await T.update_ticket(t["id"], T.TicketPatch(status="open"), ADMIN)                      # reopening needs a reason
        o = await T.update_ticket(t["id"], T.TicketPatch(status="open", note="Leaking again"), ADMIN)
        assert o["status"] == "open" and o["assigned_to"] is None
        t2 = await T.create_ticket(T.TicketIn(client_id="c1", site_id="s1", title="Light flickers"), ADMIN)
        assert t2["ticket_no"] == "TK-0002"
        with pytest.raises(HTTPException):
            await T.update_ticket(t2["id"], T.TicketPatch(status="closed"), ADMIN)                   # only resolved tickets close
    run(go())


def test_partner_raises_problem_only_at_own_site():
    async def go():
        d = await setup()
        t = await T.raise_ticket("s1", "Socket sparking in room 2", "Near the door", "electrical", "urgent", Up(), ME)
        assert t["raised_by"]["kind"] == "partner" and t["photos"][0]["kind"] == "before" and "cost" not in t
        assert await d.notifications.count_documents({"user_id": "a1"}) == 1
        with pytest.raises(HTTPException) as e:
            await T.raise_ticket("s2", "Other site problem", "", "other", "normal", None, ME)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:
            await T.raise_ticket("s1", "x", "", "other", "normal", None, ME)
        assert e.value.status_code == 400
        assert len(await T.my_tickets(ME)) == 1
        await d.b2b_clients.update_one({"id": "c1"}, {"$set": {"status": "paused"}})
        with pytest.raises(HTTPException):
            await T.raise_ticket("s1", "Paused client problem", "", "other", "normal", None, ME)
    run(go())
