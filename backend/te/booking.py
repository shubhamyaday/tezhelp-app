"""Chat concierge actions: Tez PROPOSES a booking or plan change; only the customer's own tap on Approve makes it happen.

Guarantees (enforced here, not in the prompt):
  * Tez has no tool that books, pays, or changes a plan. `propose_*` stores a single-use proposal; nothing is held or charged.
  * A proposal belongs to one customer, expires (default 15 min), can be approved once, and is bound to the exact details shown.
  * Approval re-checks the price and the slot. If the price moved or the slot went, nothing happens and Tez must propose again.
  * Covered visits are booked on approval. Anything not covered becomes a booking awaiting the customer's own payment in the app;
    it is confirmed only after the payment is verified (the same flow as booking in the app).
  * Admin-set limits: per-booking amount, proposals per day, paid amount per day. Every proposal and decision is audited.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Awaitable, Callable

from .common import DomainError, as_utc, new_id, now
from .principal import Principal

DEFAULT_LIMITS = {"enabled": True, "max_booking_total": 5000, "max_proposals_per_day": 10, "max_paid_per_day": 15000, "proposal_ttl_mins": 15}


@dataclass
class BookingBridge:
    """The few TezHelp operations chat actions may use. Injected so tests can fake them and nothing else is reachable."""
    quote: Callable[[str, dict], Awaitable[dict]]           # (user_id, QuoteIn-like dict) -> build_quote result
    create: Callable[[str, dict], Awaitable[dict]]          # (user_id, BookingIn-like dict) -> {"booking", "payment"}
    slot_free: Callable[[str, str, str], Awaitable[bool]]   # (service_id, date, slot)
    overview: Callable[[str], Awaitable[dict]]              # home plan overview
    plan_quote: Callable[[str, list, str], Awaitable[dict]]  # (user_id, items, when)
    plan_apply: Callable[[str, list, str, str], Awaitable[dict]]  # (user_id, items, when, idem)
    release: Callable[[str, str], Awaitable[bool]] | None = None   # (user_id, booking_id) -> True if an unpaid held booking was cancelled
    change_preview: Callable[[str, str, dict], Awaitable[dict]] | None = None   # (user_id, op, args) -> {title, lines, note, args}; writes nothing
    change_apply: Callable[[str, str, dict], Awaitable[dict]] | None = None     # (user_id, op, args) -> {message}; only after the customer's tap


def _pid() -> str:
    return new_id("PRP")


class ChatActions:
    def __init__(self, db, bridge: BookingBridge, audit, notifier=None):
        self._db, self._b, self._audit, self._notifier = db, bridge, audit, notifier

    # ------------------------------------------------------------------ limits
    async def limits(self) -> dict:
        row = await self._db.settings.find_one({"id": "global"}, {"te_actions": 1}) or {}
        return {**DEFAULT_LIMITS, **(row.get("te_actions") or {})}

    async def _check_caps(self, customer_id: str, amount: float, lim: dict) -> None:
        if not lim["enabled"]:
            raise DomainError("actions_disabled", "Booking from chat is switched off right now. The customer can book in the app.")
        if amount > float(lim["max_booking_total"]):
            raise DomainError("over_limit", f"This is above the ₹{lim['max_booking_total']:,.0f} limit for booking from chat. The customer can book it in the app, or Tez can pass it to the team.")
        start = now().replace(hour=0, minute=0, second=0, microsecond=0)
        todays = [p async for p in self._db.te_proposals.find({"customer_id": customer_id, "created_at": {"$gte": start}}, {"_id": 0, "amount": 1, "status": 1})]
        if len(todays) >= int(lim["max_proposals_per_day"]):
            raise DomainError("daily_limit", "Tez has reached today's limit of proposals for this home. The customer can book in the app or try tomorrow.")
        spent = sum(float(p.get("amount") or 0) for p in todays if p["status"] in ("approved", "awaiting_payment"))
        if spent + amount > float(lim["max_paid_per_day"]):
            raise DomainError("daily_limit", "That would go over today's limit for chat bookings. The customer can book in the app.")

    # ------------------------------------------------------------------ propose
    async def propose_booking(self, principal: Principal, *, home_id: str | None, homes, service_id: str, units: int,
                              date: str, slot: str, notes: str = "") -> dict:
        home = await homes.require_home(principal, home_id)
        body = {"service_id": service_id, "household_id": home["id"], "units": units, "date": date, "slot": slot, "use_membership": True,
                "addons": [], "frequency": "once"}
        try:
            q = await self._b.quote(principal.customer_id, body)
        except DomainError:
            raise
        except Exception as e:  # HTTPException from the quote: surface its message as a normal rejection
            raise DomainError("not_bookable", getattr(e, "detail", None) or "That can't be booked as asked.") from e
        if not await self._b.slot_free(service_id, date, slot):
            raise DomainError("slot_unavailable", "That slot is not open. Check availability and propose another time.")
        lim = await self.limits()
        total = float(q["total"])
        await self._check_caps(principal.customer_id, total, lim)
        ttl = int(lim["proposal_ttl_mins"])
        doc = {"id": _pid(), "customer_id": principal.customer_id, "kind": "booking", "status": "pending", "home_id": home["id"],
               "payload": {**body, "notes": (notes or "")[:400]}, "amount": total, "covered": bool(q["covered"]),
               "summary": {"title": q["service"]["name"], "date": date, "slot": slot, "units": units, "unit_label": q["service"].get("unit_label"),
                           "covered": bool(q["covered"]), "coverage_note": q.get("note") or "", "total_inr": total,
                           "lines": [{"name": l.get("name"), "amount": l.get("amount"), "amount_incl_gst": l.get("amount_incl_gst")} for l in q.get("lines", [])],
                           "home": home.get("name") or "Home"},
               "created_at": now(), "expires_at": now() + timedelta(minutes=ttl)}
        await self._db.te_proposals.insert_one(dict(doc))
        return {"ok": True, "proposal": self._view(doc), "instruction": (
            "Nothing is booked yet. Tell the customer the card below needs their tap on Approve (covered) or Approve & pay (not covered). "
            "Read out only the service, date, slot, units and the amount from this result.")}

    async def propose_plan_change(self, principal: Principal, *, items: list[dict], when: str) -> dict:
        try:
            q = await self._b.plan_quote(principal.customer_id, items, when)
        except DomainError:
            raise
        except Exception as e:
            raise DomainError("not_allowed", getattr(e, "detail", None) or "That change can't be made.") from e
        lim = await self.limits()
        await self._check_caps(principal.customer_id, float(q.get("due_today") or 0), lim)
        doc = {"id": _pid(), "customer_id": principal.customer_id, "kind": "plan_change", "status": "pending", "home_id": None,
               "payload": {"items": items, "when": when}, "amount": float(q.get("due_today") or 0), "covered": False,
               "summary": {"title": "Change your home plan", "when": when, "monthly_total_inr": q["monthly_total"], "due_today_inr": q.get("due_today", 0),
                           "note": q.get("note", ""), "lines": [{"name": f"{l['name']}: {l['target_units']} {l['unit_label']}(s), {l['frequency_label']}",
                                                                "amount": l["monthly_extra_ex_gst"], "amount_incl_gst": l.get("monthly_extra_incl_gst")} for l in q["lines"]]},
               "created_at": now(), "expires_at": now() + timedelta(minutes=int(lim["proposal_ttl_mins"]))}
        await self._db.te_proposals.insert_one(dict(doc))
        return {"ok": True, "proposal": self._view(doc), "instruction": "Nothing is changed yet. The customer must tap Approve on the card."}

    async def propose_change(self, principal: Principal, *, op: str, args: dict) -> dict:
        """A change to the customer's own home details, name or bookings (no money moves). Same rule as the others: Tez prepares, the customer taps."""
        if not self._b.change_preview or not self._b.change_apply:
            raise DomainError("actions_unavailable", "Changes from chat are not available right now. The customer can make them in the app.")
        lim = await self.limits()
        await self._check_caps(principal.customer_id, 0.0, lim)
        try:
            pv = await self._b.change_preview(principal.customer_id, op, args)
        except DomainError:
            raise
        except Exception as e:  # noqa: BLE001
            raise DomainError("not_allowed", getattr(e, "detail", None) or "That change can't be made.") from e
        doc = {"id": _pid(), "customer_id": principal.customer_id, "kind": "change", "status": "pending", "home_id": None,
               "payload": {"op": op, "args": pv["args"]}, "amount": 0.0, "covered": False,
               "summary": {"title": pv["title"], "op": op, "lines": pv["lines"], "note": pv.get("note", "")},
               "created_at": now(), "expires_at": now() + timedelta(minutes=int(lim["proposal_ttl_mins"]))}
        await self._db.te_proposals.insert_one(dict(doc))
        return {"ok": True, "proposal": self._view(doc), "instruction": (
            "Nothing is changed yet. Tell the customer, in one sentence, what is ready and that it takes their tap on Approve on the card below. "
            "Do not say it is done.")}

    async def upgrade_options(self, principal: Principal) -> dict:
        """Read only: the plans a member could move to, with real prices. Tez can't grant or charge: the member pays in the app and the plan then updates itself."""
        try:
            from backend.membership_engine import quote_membership
        except ModuleNotFoundError:
            from membership_engine import quote_membership
        cur = await self._db.memberships.find_one({"user_id": principal.customer_id, "status": {"$in": ["active", "paused"]}}, {"_id": 0, "plan_id": 1, "plan_name": 1, "household_id": 1, "end_date": 1})
        plans = await self._db.plans.find({"active": True, "archived": {"$ne": True}}, {"_id": 0}).sort("sort", 1).to_list(20)
        out = []
        for p in plans:
            try:
                q = await quote_membership(p["id"], cur.get("household_id") if cur else None)
            except Exception:  # noqa: BLE001
                continue
            out.append({"plan_id": p["id"], "name": p["name"], "is_current": bool(cur and cur.get("plan_id") == p["id"]), "price_inr": q.get("due_today", p.get("price")),
                        "benefits": (p.get("benefits") or [])[:4], "link": f"/membership/choose?plan={p['id']}"})
        return {"current": {"plan": (cur or {}).get("plan_name"), "ends": (cur or {}).get("end_date")} if cur else None, "plans": out,
                "links": [{"label": f"See {x['name']}", "href": x["link"]} for x in out if not x["is_current"]][:3],
                "instruction": ("Suggest only what fits what the customer said. You cannot upgrade, charge or change the plan: the customer opens the plan in the app, pays there, and the plan updates by itself. "
                                "Never say they have been upgraded. Use only these prices.")}

    # ------------------------------------------------------------------ read
    def _view(self, d: dict) -> dict:
        return {"proposal_id": d["id"], "kind": d["kind"], "status": d["status"], "summary": d["summary"], "amount_inr": d["amount"],
                "expires_at": as_utc(d["expires_at"]).isoformat(), "booking_id": d.get("booking_id")}

    async def _own(self, principal: Principal, pid: str) -> dict:
        d = await self._db.te_proposals.find_one({"id": pid, "customer_id": principal.customer_id})
        if not d:
            raise DomainError("not_found", "That proposal was not found.")
        if d["status"] == "pending" and as_utc(d["expires_at"]) < now():
            await self._db.te_proposals.update_one({"id": pid, "status": "pending"}, {"$set": {"status": "expired"}})
            d["status"] = "expired"
        return d

    async def get(self, principal: Principal, pid: str) -> dict:
        return self._view(await self._own(principal, pid))

    async def open_for(self, principal: Principal) -> list[dict]:
        out = []
        async for d in self._db.te_proposals.find({"customer_id": principal.customer_id, "status": {"$in": ["pending", "awaiting_payment"]}}).sort("created_at", -1).limit(5):
            if d["status"] == "pending" and as_utc(d["expires_at"]) < now():
                await self._db.te_proposals.update_one({"id": d["id"], "status": "pending"}, {"$set": {"status": "expired"}})
                continue
            out.append(self._view(d))
        return out

    # ------------------------------------------------------------------ the customer's decision
    async def approve(self, principal: Principal, pid: str) -> dict:
        d = await self._own(principal, pid)
        if d["status"] != "pending":
            raise DomainError("not_pending", f"This proposal is {d['status'].replace('_', ' ')}.")
        claimed = await self._db.te_proposals.update_one({"id": pid, "customer_id": principal.customer_id, "status": "pending"},
                                                         {"$set": {"status": "approving"}})
        if not claimed.modified_count:
            raise DomainError("not_pending", "This proposal is already being handled.")
        try:
            result = await (self._approve_booking(principal, d) if d["kind"] == "booking" else self._approve_change(principal, d) if d["kind"] == "change" else self._approve_plan(principal, d))
        except DomainError as e:
            await self._db.te_proposals.update_one({"id": pid}, {"$set": {"status": "expired" if e.code in ("price_changed", "slot_unavailable") else "pending",
                                                                          "failure": e.message}})
            await self._audit.record(customer_id=principal.customer_id, actor="customer", action="proposal.approve", tool=d["kind"], outcome="rejected", error=f"{e.code}: {e.message}", input={"proposal_id": pid})
            raise
        except Exception as e:  # noqa: BLE001
            await self._db.te_proposals.update_one({"id": pid}, {"$set": {"status": "pending", "failure": e.__class__.__name__}})
            await self._audit.record(customer_id=principal.customer_id, actor="customer", action="proposal.approve", tool=d["kind"], outcome="error", error=e.__class__.__name__, input={"proposal_id": pid})
            msg = getattr(e, "detail", None)
            raise DomainError("approve_failed", msg if isinstance(msg, str) else "That could not be completed. Nothing was charged. Please try again.") from e
        await self._audit.record(customer_id=principal.customer_id, actor="customer", action="proposal.approve", tool=d["kind"], outcome="ok",
                                 input={"proposal_id": pid}, result={"status": result["proposal"]["status"]})
        return result

    async def _approve_booking(self, principal: Principal, d: dict) -> dict:
        p = d["payload"]
        q = await self._b.quote(principal.customer_id, p)       # re-check price and coverage at the moment of approval
        if abs(float(q["total"]) - float(d["amount"])) > 0.009 or bool(q["covered"]) != bool(d["covered"]):
            raise DomainError("price_changed", "The price or coverage changed since this was proposed. Please ask Tez to propose it again.")
        if not await self._b.slot_free(p["service_id"], p["date"], p["slot"]):
            raise DomainError("slot_unavailable", "That slot was just taken. Please ask Tez for another time.")
        res = await self._b.create(principal.customer_id, {**p, "idempotency_key": f"tez-{d['id']}", "notes": p.get("notes", "")})
        b = res["booking"]
        paid_needed = res.get("payment") is not None
        status = "awaiting_payment" if paid_needed else "approved"
        await self._db.te_proposals.update_one({"id": d["id"]}, {"$set": {"status": status, "booking_id": b["id"], "decided_at": now()}})
        d = await self._db.te_proposals.find_one({"id": d["id"]})
        return {"proposal": self._view(d), "booking": {"id": b["id"], "code": b.get("code"), "status": b["status"], "date": b["date"], "slot": b["slot"],
                                                        "total": b["total"]}, "payment": res.get("payment")}

    async def _approve_change(self, principal: Principal, d: dict) -> dict:
        p = d["payload"]
        res = await self._b.change_apply(principal.customer_id, p["op"], p["args"])
        await self._db.te_proposals.update_one({"id": d["id"]}, {"$set": {"status": "approved", "decided_at": now()}})
        d = await self._db.te_proposals.find_one({"id": d["id"]})
        return {"proposal": self._view(d), "result": res}

    async def _approve_plan(self, principal: Principal, d: dict) -> dict:
        p = d["payload"]
        res = await self._b.plan_apply(principal.customer_id, p["items"], p["when"], f"tez-{d['id']}")
        paid_needed = res.get("payment") is not None
        await self._db.te_proposals.update_one({"id": d["id"]}, {"$set": {"status": "awaiting_payment" if paid_needed else "approved", "decided_at": now()}})
        d = await self._db.te_proposals.find_one({"id": d["id"]})
        return {"proposal": self._view(d), "payment": res.get("payment"), "saved": bool(res.get("saved"))}

    async def decline(self, principal: Principal, pid: str) -> dict:
        d = await self._own(principal, pid)
        if d["status"] != "pending":
            raise DomainError("not_pending", f"This proposal is {d['status'].replace('_', ' ')}.")
        await self._db.te_proposals.update_one({"id": pid, "status": "pending"}, {"$set": {"status": "declined", "decided_at": now()}})
        await self._audit.record(customer_id=principal.customer_id, actor="customer", action="proposal.decline", tool=d["kind"], outcome="ok", input={"proposal_id": pid})
        return self._view(await self._db.te_proposals.find_one({"id": pid}))

    async def cancel(self, principal: Principal, pid: str) -> dict:
        """The customer withdraws a proposal. If it already holds an unpaid slot, the hold is released so others can book it.
        A booking that has been paid is never touched here: it goes through the normal cancellation rules in the app."""
        d = await self._own(principal, pid)
        if d["status"] == "pending":
            await self._db.te_proposals.update_one({"id": pid, "status": "pending"}, {"$set": {"status": "cancelled", "decided_at": now()}})
        elif d["status"] == "awaiting_payment":
            if d["kind"] == "booking" and d.get("booking_id"):
                released = bool(self._b.release) and await self._b.release(principal.customer_id, d["booking_id"])
                if not released:
                    raise DomainError("cannot_release", "This booking can no longer be cancelled here. Open it under My bookings.")
            await self._db.te_proposals.update_one({"id": pid, "status": "awaiting_payment"}, {"$set": {"status": "cancelled", "decided_at": now()}})
        else:
            raise DomainError("not_cancellable", f"This proposal is {d['status'].replace('_', ' ')}.")
        await self._audit.record(customer_id=principal.customer_id, actor="customer", action="proposal.cancel", tool=d["kind"], outcome="ok",
                                 input={"proposal_id": pid, "was": d["status"]})
        return self._view(await self._db.te_proposals.find_one({"id": pid}))

    # ------------------------------------------------------------------ concierge reads
    async def my_bookings(self, principal: Principal, limit: int = 8) -> dict:
        rows = []
        async for b in self._db.bookings.find({"user_id": principal.customer_id, "status": {"$in": ["confirmed", "pending_payment", "completed", "in_progress", "assigned"]}},
                                              {"_id": 0, "id": 1, "code": 1, "service_name": 1, "date": 1, "slot": 1, "status": 1, "covered": 1, "total": 1, "household_id": 1}
                                              ).sort("date", -1).limit(limit):
            rows.append(b)
        return {"bookings": rows}

    async def overview(self, principal: Principal) -> dict:
        return await self._b.overview(principal.customer_id)
