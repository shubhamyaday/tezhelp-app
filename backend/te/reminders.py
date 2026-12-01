"""Care reminders. Stored in `te_reminders` and *actually delivered*: `deliver_due` (called from the app's existing
reminder loop) sends an in-app + push notification on the due date and rolls recurring reminders forward."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from .common import DomainError, iso, new_id, now
from .homes import HomeContextService
from .principal import Principal

RECURRENCE = ("none", "monthly", "quarterly", "half_yearly", "yearly")
MONTHS = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "yearly": 12}
IST = timezone(timedelta(hours=5, minutes=30))


def today_ist() -> date:
    return datetime.now(IST).date()


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    last = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))


class ReminderService:
    def __init__(self, db, homes: HomeContextService, notifier):
        self._col, self._homes, self._notifier = db.te_reminders, homes, notifier

    async def create(self, principal: Principal, *, home_id: str | None, title: str, due_date: date, recurrence: str,
                     notes: str | None, appliance_id: str | None, idempotency_key: str | None) -> dict:
        if recurrence not in RECURRENCE:
            raise DomainError("validation", f"recurrence must be one of {RECURRENCE}")
        if due_date < today_ist():
            raise DomainError("validation", "due_date is in the past; ask the customer for a future date.")
        if due_date > today_ist() + timedelta(days=366 * 3):
            raise DomainError("validation", "due_date is too far in the future (max 3 years).")
        if appliance_id:
            raise DomainError("validation", "TezHelp does not store appliances yet, so appliance_id cannot be used. Put the appliance in the title.")
        home = await self._homes.require_home(principal, home_id)
        if idempotency_key:
            existing = await self._col.find_one({"customer_id": principal.customer_id, "idempotency_key": idempotency_key})
            if existing:
                return self._view(existing, duplicate=True)
        doc = {"_id": new_id("REM"), "customer_id": principal.customer_id, "home_id": home["id"], "title": title.strip(),
               "due_date": due_date.isoformat(), "recurrence": recurrence, "notes": (notes or "").strip() or None,
               "status": "active", "idempotency_key": idempotency_key, "created_at": now(), "created_by": "te"}
        await self._col.insert_one(doc)
        return self._view(doc, duplicate=False)

    def _view(self, doc: dict, duplicate: bool) -> dict:
        return {"reminder_id": doc["_id"], "home_id": doc["home_id"], "title": doc["title"], "due_date": iso(doc["due_date"]),
                "recurrence": doc["recurrence"], "status": doc["status"], "already_existed": duplicate,
                "will_notify_in_app": True,
                # Push goes through TezHelp's existing relay; this says whether it is configured, not whether it will arrive.
                "push_configured": bool(self._notifier.push_configured)}

    async def deliver_due(self) -> int:
        """Send today's (and overdue) reminders once each. Safe to call repeatedly: notifications are de-duplicated."""
        today = today_ist().isoformat()
        sent = 0
        async for r in self._col.find({"status": "active", "due_date": {"$lte": today}}):
            await self._notifier.notify(r["customer_id"], f"Reminder: {r['title']}",
                                        (r.get("notes") or "A care reminder you set with Tez is due."), None,
                                        ntype="tez_reminder", dedupe=f"te-rem:{r['_id']}:{r['due_date']}")
            sent += 1
            if r.get("recurrence", "none") == "none":
                await self._col.update_one({"_id": r["_id"]}, {"$set": {"status": "done", "completed_at": now()}})
            else:
                nxt = add_months(date.fromisoformat(r["due_date"]), MONTHS[r["recurrence"]])
                while nxt <= today_ist():
                    nxt = add_months(nxt, MONTHS[r["recurrence"]])
                await self._col.update_one({"_id": r["_id"]}, {"$set": {"due_date": nxt.isoformat()}})
        return sent
