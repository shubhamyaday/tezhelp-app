"""Autopilot: Tez runs a member's routine on their behalf, inside a standing mandate the customer sets in the app.

What a mandate can allow today: Tez books the member's *covered* visits (already paid for by the plan, so it costs the customer nothing) on the days
and times they prefer. It never books anything that needs a payment, never changes the plan, and stops the moment the mandate is paused or switched
off. Only the customer can grant or change a mandate (there is no Tez tool for it). Every action is logged, notified and written to the audit trail.

Also here: a gentle nudge when a vendor quote has been waiting for the customer for a day.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone

from .common import DomainError, now
from .principal import Principal

log = logging.getLogger("te.autopilot")
IST = timezone(timedelta(hours=5, minutes=30))
WINDOWS = {"any": (0, 24), "morning": (6, 12), "afternoon": (12, 16), "evening": (16, 22)}
DEFAULT = {"enabled": False, "paused": False, "preferred_days": [], "preferred_window": "any", "max_per_week": 2}
LIVE = ["confirmed", "pending_payment", "assigned", "in_progress"]
LEAD_DAYS = 3                      # book a visit when it is due within this many days
QUOTE_NUDGE_HOURS = 24


def _today() -> date:
    return datetime.now(IST).date()


def _hour(slot: str) -> int | None:
    m = re.search(r"(\d{1,2}):(\d{2})", slot or "")
    return int(m.group(1)) if m else None


class Autopilot:
    def __init__(self, db, bridge, availability_fn, audit, notifier):
        self._db, self._b, self._avail, self._audit, self._notifier = db, bridge, availability_fn, audit, notifier

    # ------------------------------------------------------------------ mandate (customer-only)
    async def get(self, customer_id: str) -> dict:
        row = await self._db.te_mandates.find_one({"customer_id": customer_id}, {"_id": 0}) or {}
        return {**DEFAULT, **{k: v for k, v in row.items() if k in DEFAULT}, "granted_at": (row.get("granted_at").isoformat() if row.get("granted_at") else None)}

    async def set(self, customer_id: str, *, enabled: bool | None = None, paused: bool | None = None, preferred_days: list[int] | None = None,
                  preferred_window: str | None = None, max_per_week: int | None = None) -> dict:
        upd: dict = {}
        if enabled is not None:
            upd["enabled"] = bool(enabled)
            if enabled:
                upd["granted_at"] = now()
        if paused is not None:
            upd["paused"] = bool(paused)
        if preferred_days is not None:
            if any((not isinstance(d, int)) or d < 0 or d > 6 for d in preferred_days):
                raise DomainError("validation", "Days must be 0 (Monday) to 6 (Sunday).")
            upd["preferred_days"] = sorted(set(preferred_days))
        if preferred_window is not None:
            if preferred_window not in WINDOWS:
                raise DomainError("validation", f"Time of day must be one of {', '.join(WINDOWS)}.")
            upd["preferred_window"] = preferred_window
        if max_per_week is not None:
            if not 1 <= int(max_per_week) <= 7:
                raise DomainError("validation", "Visits per week must be between 1 and 7.")
            upd["max_per_week"] = int(max_per_week)
        if upd:
            await self._db.te_mandates.update_one({"customer_id": customer_id}, {"$set": {**upd, "updated_at": now()}}, upsert=True)
            await self._audit.record(customer_id=customer_id, actor="customer", action="autopilot.mandate", tool="mandate", outcome="ok",
                                     input={k: (v if k != "granted_at" and k != "updated_at" else "") for k, v in upd.items()})
        return await self.get(customer_id)

    async def activity(self, customer_id: str, limit: int = 15) -> list[dict]:
        rows = await self._db.te_autopilot_log.find({"customer_id": customer_id}, {"_id": 0}).sort("at", -1).to_list(limit)
        return [{**r, "at": r["at"].isoformat() if hasattr(r["at"], "isoformat") else r["at"]} for r in rows]

    async def _log(self, customer_id: str, kind: str, summary: str, **extra) -> None:
        await self._db.te_autopilot_log.insert_one({"customer_id": customer_id, "kind": kind, "summary": summary, "at": now(), **extra})

    # ------------------------------------------------------------------ the loop
    async def switched_on(self) -> bool:
        row = await self._db.settings.find_one({"id": "global"}, {"te_autopilot_enabled": 1}) or {}
        return bool(row.get("te_autopilot_enabled", True))

    async def run_once(self) -> dict:
        out = {"booked": 0, "skipped": 0, "nudged": 0}
        if not await self.switched_on():
            return out
        async for m in self._db.te_mandates.find({"enabled": True, "paused": {"$ne": True}}):
            try:
                r = await self.run_for(m["customer_id"], m)
                out["booked"] += r["booked"]
                out["skipped"] += r["skipped"]
            except Exception as e:  # noqa: BLE001 - one customer's problem never stops the rest
                log.error("autopilot failed for a customer: %s", e.__class__.__name__)
        out["nudged"] = await self.nudge_quotes()
        return out

    async def run_for(self, customer_id: str, mandate: dict | None = None) -> dict:
        res = {"booked": 0, "skipped": 0}
        m = {**DEFAULT, **(mandate or await self._db.te_mandates.find_one({"customer_id": customer_id}) or {})}
        if not m["enabled"] or m["paused"]:
            return res
        today = _today()
        since = now() - timedelta(days=7)
        week = await self._db.te_autopilot_log.count_documents({"customer_id": customer_id, "kind": "booked", "at": {"$gte": since}})
        day_start = now().replace(hour=0, minute=0, second=0, microsecond=0)
        if await self._db.te_autopilot_log.count_documents({"customer_id": customer_id, "kind": "booked", "at": {"$gte": day_start}}) >= 1:
            return res                                           # at most one autonomous booking per customer per day
        if week >= int(m["max_per_week"]):
            return res
        ov = await self._b.overview(customer_id)
        mem = ov.get("membership")
        if not mem:
            return res
        days_left = int(mem.get("days_left") or 0)
        for row in ov.get("coverage", []):
            remaining = int(row.get("visits_remaining") or 0)
            if remaining <= 0 or days_left <= 0:
                continue
            sid = row["service_id"]
            upcoming = await self._db.bookings.count_documents({"user_id": customer_id, "service_id": sid, "date": {"$gte": today.isoformat()}, "status": {"$in": LIVE}})
            if upcoming:
                continue
            last = await self._db.bookings.find({"user_id": customer_id, "service_id": sid, "status": {"$in": LIVE + ["completed"]}}, {"date": 1}).sort("date", -1).to_list(1)
            anchor = date.fromisoformat(last[0]["date"]) if last else today - timedelta(days=7)
            interval = max(3, days_left // remaining)
            target = max(today + timedelta(days=1), anchor + timedelta(days=interval))
            if target > today + timedelta(days=LEAD_DAYS):
                continue
            outcome = await self._book(customer_id, mem, row, target, m)
            res["booked" if outcome else "skipped"] += 1
            if outcome:
                break                                            # one per run
        return res

    async def _book(self, customer_id: str, mem: dict, row: dict, target: date, m: dict) -> bool:
        sid = row["service_id"]
        svc = await self._db.services.find_one({"id": sid, "active": True}, {"_id": 0})
        if not svc:
            return False
        try:
            days = await self._avail(svc, None, member=True)
        except TypeError:
            days = await self._avail(svc, None)
        lo, hi = WINDOWS.get(m["preferred_window"], WINDOWS["any"])
        want = set(m["preferred_days"] or range(7))
        for d in days:
            dd = date.fromisoformat(d["date"])
            if dd < target or dd.weekday() not in want:
                continue
            for s in d["slots"]:
                h = _hour(s["time"])
                if h is None or not (lo <= h < hi):
                    continue
                body = {"service_id": sid, "household_id": mem.get("household_id"), "units": int(row.get("covered_units_per_visit") or 1), "date": d["date"],
                        "slot": s["time"], "use_membership": True, "addons": [], "frequency": "once"}
                try:
                    q = await self._b.quote(customer_id, body)
                    if not q.get("covered") or float(q.get("total") or 0) > 0:
                        await self._log(customer_id, "skipped", f"{row['name']}: not fully covered by the plan, so Tez left it for the customer.", service_id=sid)
                        return False
                    if not await self._b.slot_free(sid, d["date"], s["time"]):
                        continue
                    res = await self._b.create(customer_id, {**body, "idempotency_key": f"autopilot-{customer_id}-{sid}-{d['date']}", "notes": "Booked by Tez on the customer's standing instruction."})
                except Exception as e:  # noqa: BLE001
                    await self._log(customer_id, "failed", f"{row['name']}: could not book ({getattr(e, 'detail', None) or e.__class__.__name__}).", service_id=sid)
                    await self._audit.record(customer_id=customer_id, actor="tez_autopilot", action="autopilot.book", tool="booking", outcome="error", error=e.__class__.__name__)
                    return False
                if res.get("payment") is not None:                    # should be impossible for a covered booking; never leave something unpaid behind
                    await self._log(customer_id, "failed", f"{row['name']}: a payment was asked for, so Tez stopped.", service_id=sid)
                    return False
                b = res["booking"]
                when = f"{dd.strftime('%a %-d %b')} at {s['time']}"
                await self._log(customer_id, "booked", f"Booked {row['name']} for {when} (covered by the plan).", service_id=sid, booking_id=b["id"])
                await self._audit.record(customer_id=customer_id, actor="tez_autopilot", action="autopilot.book", tool="booking", outcome="ok",
                                         input={"service_id": sid, "date": d["date"], "slot": s["time"]}, result={"booking_id": b["id"]})
                await self._notifier.notify(customer_id, f"Tez booked your {row['name']}", f"{when}, covered by your plan. Change or cancel any time in Bookings.", dedupe=f"ap-{b['id']}")
                return True
        await self._log(customer_id, "skipped", f"{row['name']}: no open slot on your preferred days yet. Tez will try again.", service_id=sid)
        return False

    # ------------------------------------------------------------------ quote follow-up
    async def nudge_quotes(self) -> int:
        n = 0
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=QUOTE_NUDGE_HOURS)).isoformat().replace("+00:00", "Z")
        async for l in self._db.vendor_leads.find({"status": "quoted", "quote.at": {"$lte": cutoff}}):
            r = await self._db.te_requests.find_one({"_id": l["request_id"], "approval": None})
            if not r or r.get("provider"):
                continue
            if await self._db.vendor_leads.count_documents({"request_id": r["_id"], "status": {"$in": ["won", "started", "work_done", "confirmed"]}}):
                continue
            cat = (r.get("category") or "your request").replace("_", " ")
            await self._notifier.notify(r["customer_id"], "Your quote is still waiting", f"A verified provider has quoted for your {cat}. Ask Tez to go through it with you, or pick one in the app.", dedupe=f"qn-{r['_id']}")
            n += 1
        return n
