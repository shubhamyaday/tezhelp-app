"""Home context retrieval from TezHelp's real data.

A "home" is a TezHelp household (`households`, owned by `user_id`). Every query is scoped by the authenticated
customer; another customer's household is indistinguishable from a missing one. TezHelp does not yet store appliances,
kitchens or room details, so those are reported as *not on file* rather than invented.
"""
from __future__ import annotations

import re
from typing import Any

from .common import DomainError, iso
from .principal import Principal

TOPICS = ("profile", "address", "rooms", "appliances", "preferences", "instructions", "service_history",
          "bookings", "requests", "reminders", "membership")
UPCOMING = ("confirmed", "pending_payment", "in_progress")


def _tokens(text: str | None) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 2]


def _matches(item: Any, tokens: list[str]) -> bool:
    return not tokens or any(t in str(item).lower() for t in tokens)


def _view(h: dict) -> dict:
    return {"home_id": h["id"], "label": h.get("name") or "Home"}


class HomeContextService:
    def __init__(self, db, membership_fn=None, today_fn=None):
        self._db = db
        self._membership = membership_fn            # async (user_id) -> dict | None   (core.active_membership + membership_view)
        self._today = today_fn

    async def _households(self, customer_id: str) -> list[dict]:
        cur = self._db.households.find({"user_id": customer_id, "archived": {"$ne": True}}, {"_id": 0})
        return await cur.to_list(50)

    async def list_homes(self, principal: Principal) -> list[dict]:
        return [_view(h) for h in await self._households(principal.customer_id)]

    async def require_home(self, principal: Principal, home_id: str | None) -> dict:
        hs = await self._households(principal.customer_id)
        if home_id:
            for h in hs:
                if h["id"] == home_id:
                    return h
            raise DomainError("not_found", "No such home on this account.")
        if not hs:
            raise DomainError("no_home", "There is no home on file for this account yet. The customer can add one under Profile > Households.")
        if len(hs) > 1:
            raise DomainError("home_selection_required", "This account has more than one home; ask the customer which one. Homes: "
                              + "; ".join(f"{h['id']} ({h.get('name') or 'Home'}, {h.get('society', '')})" for h in hs))
        return hs[0]

    async def get_context(self, principal: Principal, *, home_id: str | None, topics: list[str] | None, focus: str | None) -> dict:
        home = await self.require_home(principal, home_id)
        topics = [t for t in (topics or ["profile", "address", "rooms", "appliances"]) if t in TOPICS]
        tokens = _tokens(focus)
        hid, cid = home["id"], principal.customer_id
        out: dict[str, Any] = {"home_id": hid, "label": home.get("name") or "Home"}

        if "profile" in topics:
            u = await self._db.users.find_one({"id": cid}, {"_id": 0, "name": 1}) or {}
            out["profile"] = {"customer_name": u.get("name")}
        if "address" in topics:
            parts = [home.get("flat"), home.get("society"), home.get("address"), home.get("locality"),
                     " ".join(x for x in (home.get("city"), home.get("pincode")) if x)]
            out["address"] = ", ".join(p for p in parts if p) or None
        if "rooms" in topics:
            out["rooms"] = {"bathrooms": home.get("bathrooms")}
        if "appliances" in topics:
            out["appliances"] = []                     # TezHelp does not store appliances yet
        if "preferences" in topics:
            out["preferences"] = (home.get("preferences") or "").strip() or None
        if "instructions" in topics:
            ai = (home.get("access_instructions") or "").strip()
            out["instructions"] = [ai] if ai and _matches(ai, tokens) else []
        if "service_history" in topics:
            cur = self._db.bookings.find({"user_id": cid, "household_id": hid, "status": "completed"},
                                         {"_id": 0, "code": 1, "service_name": 1, "date": 1, "slot": 1, "status": 1}).sort("date", -1).limit(50)
            hist = [{"date": b["date"], "service": b["service_name"], "slot": b.get("slot"), "booking": b.get("code")}
                    for b in await cur.to_list(50) if _matches(b.get("service_name"), tokens)]
            out["service_history"] = hist[:20]
        if "bookings" in topics:
            today = self._today() if self._today else None
            q: dict = {"user_id": cid, "household_id": hid, "status": {"$in": list(UPCOMING)}}
            if today:
                q["date"] = {"$gte": today}
            cur = self._db.bookings.find(q, {"_id": 0, "code": 1, "service_name": 1, "date": 1, "slot": 1, "status": 1,
                                             "payment_status": 1}).sort("date", 1).limit(10)
            out["bookings"] = [{"booking": b["code"], "service": b["service_name"], "date": b["date"], "slot": b.get("slot"),
                                "status": b["status"], "payment_status": b.get("payment_status")} for b in await cur.to_list(10)]
        if "requests" in topics:
            cur = self._db.te_requests.find({"customer_id": cid, "home_id": hid},
                                            {"_id": 1, "category": 1, "subcategory": 1, "status": 1, "description": 1,
                                             "created_at": 1}).sort("created_at", -1).limit(10)
            out["requests"] = [{"request_id": r["_id"], "category": r["category"], "subcategory": r.get("subcategory"),
                                "status": r["status"], "description": r["description"][:160], "created_at": iso(r["created_at"])}
                               for r in await cur.to_list(10) if _matches(r, tokens)]
        if "reminders" in topics:
            cur = self._db.te_reminders.find({"customer_id": cid, "home_id": hid, "status": "active"}).sort("due_date", 1).limit(10)
            out["reminders"] = [{"reminder_id": r["_id"], "title": r["title"], "due_date": iso(r["due_date"]),
                                 "recurrence": r.get("recurrence", "none")} for r in await cur.to_list(10)]
        if "membership" in topics:
            m = await self._membership(cid) if self._membership else None
            out["membership"] = m or None

        out["not_on_file"] = [k for k, v in out.items()
                              if k not in ("home_id", "label", "not_on_file")
                              and (v in (None, [], {}, "") or (isinstance(v, dict) and all(x is None for x in v.values())))]
        return out
