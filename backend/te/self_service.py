"""What a member may ask Tez to do for them that used to need TezHelp Ops.

Every operation here is a fixed, named operation on the CUSTOMER'S OWN records, run through the same code the app uses.
Tez only PREPARES one (a card showing exactly what will change, before and after); the member's own tap on Approve runs it.

Deliberately NOT here, and not reachable by any tool: free or extra visits, discounts or price changes, pausing or ending a membership,
granting a plan or tier without payment, bathroom/kitchen counts (they set what a plan covers, so they go through a priced plan change),
phone number, email, PIN or login, anything about another customer, refunds (a cancellation only *requests* one; Ops pays it), and payments.
"""
from __future__ import annotations

import re
from typing import Any

from .common import DomainError

OPS = ("update_address", "update_home_details", "update_profile", "reschedule_booking", "cancel_booking", "update_booking_notes")

ADDRESS_FIELDS = {"flat": 60, "society": 120, "address": 240, "locality": 120, "city": 60, "pincode": 10}
DETAIL_FIELDS = {"home_name": ("name", 60), "access_instructions": ("access_instructions", 400), "preferences": ("preferences", 400)}
LABELS = {"flat": "Flat / house no.", "society": "Society / building", "address": "Address", "locality": "Locality", "city": "City", "pincode": "Pincode",
          "name": "Home name", "access_instructions": "Access instructions", "preferences": "Preferences"}


def _detail(e: Exception, default: str) -> str:
    d = getattr(e, "detail", None)
    return d if isinstance(d, str) and d else default


async def _home(core, uid: str, home_id: str | None) -> dict:
    q: dict = {"user_id": uid, "archived": {"$ne": True}}
    if home_id:
        q["id"] = home_id
    rows = await core.db.households.find(q, {"_id": 0}).to_list(5)
    if not rows:
        raise DomainError("not_found", "That home was not found on this account.")
    if len(rows) > 1:
        raise DomainError("which_home", "There is more than one home on this account. Ask the customer which one.")
    return rows[0]


async def _booking(core, uid: str, ref: str | None) -> dict:
    if not ref:
        raise DomainError("validation", "booking_id is required. Use get_my_bookings to find it.")
    b = await core.db.bookings.find_one({"user_id": uid, "$or": [{"id": ref}, {"code": ref}]}, {"_id": 0})
    if not b:
        raise DomainError("not_found", "That booking was not found on this account.")
    return b


def _clean(v: Any, limit: int) -> str:
    s = re.sub(r"\s+", " ", str(v)).strip()
    if len(s) > limit:
        raise DomainError("validation", f"That is too long (up to {limit} characters).")
    return s


async def preview(core, srv, uid: str, op: str, a: dict) -> dict:
    """Validate and describe the change. Raises DomainError if it can't be made. Writes nothing."""
    if op not in OPS:
        raise DomainError("not_allowed", "Tez can't make that change. A person at TezHelp decides that.")
    user = await core.db.users.find_one({"id": uid}, {"_id": 0})
    if not user:
        raise DomainError("not_found", "Account not found.")

    if op in ("update_address", "update_home_details"):
        h = await _home(core, uid, a.get("home_id"))
        lines, new = [], {}
        fields = {k: (k, n) for k, n in ADDRESS_FIELDS.items()} if op == "update_address" else DETAIL_FIELDS
        for key, (col, limit) in fields.items():
            if a.get(key) in (None, ""):
                continue
            val = _clean(a[key], limit)
            if key == "pincode" and not re.fullmatch(r"\d{6}", val):
                raise DomainError("validation", "A pincode has 6 digits.")
            if key in ("flat", "society", "locality") and len(val) < (1 if key == "flat" else 2):
                raise DomainError("validation", f"{LABELS.get(key, key)} is too short.")
            if val != (h.get(col) or ""):
                new[col] = val
                lines.append({"name": LABELS.get(col, col.title()), "before": h.get(col) or "not set", "after": val})
        if not new:
            raise DomainError("no_change", "That is already what is on file, so nothing needs changing.")
        title = "Update your home address" if op == "update_address" else "Update your home details"
        return {"title": title, "lines": lines, "note": "Applies straight away." if op == "update_home_details" else "Your partner will use this address from now on.",
                "args": {"home_id": h["id"], "set": new}}

    if op == "update_profile":
        name = _clean(a.get("name") or "", 80)
        if len(name) < 2:
            raise DomainError("validation", "Enter the full name.")
        if name == (user.get("name") or ""):
            raise DomainError("no_change", "That is already your name on file.")
        return {"title": "Update your name", "lines": [{"name": "Name", "before": user.get("name") or "not set", "after": name}], "note": "", "args": {"name": name}}

    b = await _booking(core, uid, a.get("booking_id"))
    what = f"{b['service_name']} ({b.get('code')})"
    if op == "reschedule_booking":
        d, slot = a.get("booking_date"), a.get("slot")
        if not d or not slot:
            raise DomainError("validation", "Both the new date and the slot are needed. Check open slots with get_service_catalogue first.")
        pol = await srv.booking_policy(b)
        if not pol["can_reschedule"]:
            raise DomainError("not_allowed", f"This visit can be rescheduled up to {pol['reschedule_cutoff_hours']} hours before it starts, or it is not in a state that allows it. Pass it to the team if it is urgent.")
        svc = await core.db.services.find_one({"id": b["service_id"]}, {"_id": 0})
        if not svc or not await srv.slot_is_free(svc, d, slot, member=srv.is_member_booking(b)):
            raise DomainError("slot_unavailable", "That slot is not open. Check availability and propose another time.")
        return {"title": f"Reschedule {what}", "lines": [{"name": "When", "before": f"{b['date']} {b['slot']}", "after": f"{d} {slot}"}],
                "note": "Your partner is re-checked for the new time.", "args": {"booking_id": b["id"], "booking_date": d, "slot": slot}}
    if op == "cancel_booking":
        if b["status"] != "pending_payment":
            pol = await srv.booking_policy(b)
            if not pol["can_cancel"]:
                raise DomainError("not_allowed", f"Visits can be cancelled up to {pol['cancel_cutoff_hours']} hours before they start. Pass it to the team if there is a special reason.")
        notes = []
        if float(b.get("amount_paid") or 0) > 0:
            notes.append("A refund will be requested. TezHelp processes it.")
        if b.get("covered"):
            notes.append("The membership visit goes back to your balance.")
        return {"title": f"Cancel {what}", "lines": [{"name": "Visit", "before": f"{b['date']} {b['slot']}", "after": "Cancelled"}],
                "note": " ".join(notes), "args": {"booking_id": b["id"]}}
    if op == "update_booking_notes":
        if b["status"] not in ("confirmed", "pending_payment"):
            raise DomainError("not_allowed", "Notes can only be changed on a visit that has not started.")
        notes = _clean(a.get("notes") or "", 400)
        if not notes:
            raise DomainError("validation", "What should the note say?")
        return {"title": f"Add a note to {what}", "lines": [{"name": "Note for your partner", "before": b.get("notes") or "none", "after": notes}], "note": "", "args": {"booking_id": b["id"], "notes": notes}}
    raise DomainError("not_allowed", "Tez can't make that change.")


async def apply(core, srv, uid: str, op: str, args: dict) -> dict:
    """Run an approved change. Re-validates first, so a stale card can never apply something that is no longer allowed."""
    user = await core.db.users.find_one({"id": uid}, {"_id": 0})
    if op in ("update_address", "update_home_details"):
        h = await _home(core, uid, args["home_id"])
        # re-check at approval time against what is on file now (the home may have changed since the card was shown)
        await core.db.households.update_one({"id": h["id"]}, {"$set": args["set"], "$unset": {"pending_change": ""}})
        try:
            from backend.household_sync import sync_bookings
        except ModuleNotFoundError:
            from household_sync import sync_bookings
        await sync_bookings(core.db, h["id"])           # upcoming visits follow the corrected address
        await core.audit(user, "household_updated_via_tez", "household", h["id"], {"before": {k: h.get(k) for k in args["set"]}, "after": args["set"]})
        return {"message": "Your home address is updated." if op == "update_address" else "Your home details are updated."}
    if op == "update_profile":
        await core.db.users.update_one({"id": uid}, {"$set": {"name": args["name"]}})
        await core.audit(user, "profile_updated_via_tez", "user", uid, {"name": args["name"]})
        return {"message": "Your name is updated."}
    try:
        if op == "reschedule_booking":
            await srv.reschedule_booking(args["booking_id"], srv.RescheduleIn(date=args["booking_date"], slot=args["slot"]), user)
            return {"message": f"Rescheduled to {args['booking_date']} {args['slot']}."}
        if op == "cancel_booking":
            await srv.cancel_booking(args["booking_id"], user)
            return {"message": "Your visit is cancelled."}
        if op == "update_booking_notes":
            b = await _booking(core, uid, args["booking_id"])
            if b["status"] not in ("confirmed", "pending_payment"):
                raise DomainError("not_allowed", "That visit has already started, so its notes can't change.")
            await core.db.bookings.update_one({"id": b["id"]}, {"$set": {"notes": args["notes"]}, "$push": {"history": {"at": core.now_iso(), "event": "customer note updated via Tez"}}})
            return {"message": "Your note is saved for the partner."}
    except DomainError:
        raise
    except Exception as e:  # noqa: BLE001 - the app's own rule failed (e.g. window closed): say so, nothing was changed
        raise DomainError("not_allowed", _detail(e, "That could not be done now. Nothing was changed.")) from e
    raise DomainError("not_allowed", "Tez can't make that change.")
