"""Unused visits, set per plan (plan field `rollover_cap`).

  rollover_cap = 0 (default)  use it or lose it: visits not used by the end of the period expire. This is what the terms say.
  rollover_cap = N            up to N unused visits of each service carry into the next period; the rest expire.

A renewal adds the next period's visits straight away. What it added is remembered, so when the period that just ended is over we
look at what was left from before (everything unused beyond what the renewal added), keep at most N of it and remove the rest.
Renewing early therefore never costs a member the days they still have left.
"""
import logging
from datetime import timedelta

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

log = logging.getLogger("rollover")


def cap_of(m: dict) -> int:
    return max(0, int((m.get("plan_snapshot") or {}).get("rollover_cap") or 0))


async def record_renewal(m: dict, added: dict) -> None:
    cur = (await db.memberships.find_one({"id": m["id"]}, {"_id": 0, "rollover_due": 1}) or {}).get("rollover_due")
    due = cur or {"at": m["end_date"], "added": {}}
    for sid, n in added.items():
        due["added"][sid] = int(due["added"].get(sid, 0)) + int(n)
    await db.memberships.update_one({"id": m["id"]}, {"$set": {"rollover_due": due}})
    await settle(m["id"])


async def settle(mid: str) -> dict:
    """If the period before the last renewal has ended, apply the plan's rollover rule. Returns what was removed per service."""
    m = await db.memberships.find_one({"id": mid}, {"_id": 0})
    due = (m or {}).get("rollover_due")
    if not m or not due or due["at"] >= today_ist().isoformat():
        return {}
    cap, removed = cap_of(m), {}
    view = await membership_view(m)
    ents = m.get("entitlements") or []
    for e in ents:
        v = next((x for x in view["entitlements"] if x["service_id"] == e["service_id"]), None)
        if not v:
            continue
        left_over = max(0, int(v["visits_remaining"]) - int(due["added"].get(e["service_id"], 0)))
        gone = max(0, left_over - cap)
        if gone:
            e["visits_total"] = max(0, int(e["visits_total"]) - gone)
            removed[e["service_id"]] = gone
    total_gone = sum(removed.values())
    upd = {"$unset": {"rollover_due": ""}}
    if total_gone:
        upd["$set"] = {"entitlements": ents}
        upd["$inc"] = {"visits_total": -total_gone}
        upd["$push"] = {"history": {"at": now_iso(), "event": f"{total_gone} unused visit{'s' if total_gone != 1 else ''} expired (rollover limit {cap})"}}
    await db.memberships.update_one({"id": mid}, upd)
    return removed


async def settle_due() -> int:
    n = 0
    async for m in db.memberships.find({"rollover_due.at": {"$lt": today_ist().isoformat()}}, {"_id": 0, "id": 1}):
        try:
            if await settle(m["id"]):
                n += 1
        except Exception as e:  # noqa: BLE001
            log.error(f"rollover settle failed for {m['id']}: {e}")
    return n
