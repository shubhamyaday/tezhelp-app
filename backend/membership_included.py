"""What a member's plan includes, and what they've used this month. Powers the 'What's included' view on the Tez AI tab."""
import math
from datetime import date, timedelta

from fastapi import APIRouter, Depends

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

included_router = APIRouter(prefix="/api/membership")
CYCLE_DAYS = 30


def freq_label(vpm: float) -> str:
    if vpm >= 4:
        return "Every week" if vpm < 8 else f"{vpm:g} visits a month"
    if vpm >= 2:
        return "Twice a month" if vpm == 2 else f"{vpm:g} visits a month"
    if vpm >= 1:
        return "Once a month"
    if vpm > 0:
        n = round(1 / vpm)
        return f"Once every {n} months"
    return "On request"


def unit_text(units: int, label: str) -> str:
    word = (label or "unit").removeprefix("per ").strip() or "unit"
    return f"{units} {word.capitalize()}" if units == 1 else f"{units} {word.capitalize()}s"


def cycle_window(m: dict, today: date) -> tuple[date, date]:
    start = date.fromisoformat(m["start_date"][:10]) + timedelta(days=int(m.get("pause_shift_days") or 0))
    idx = max(0, (today - start).days // CYCLE_DAYS)
    s = start + timedelta(days=CYCLE_DAYS * idx)
    return s, min(s + timedelta(days=CYCLE_DAYS - 1), date.fromisoformat(m["end_date"][:10]))


async def build(user: dict) -> dict:
    m = await active_membership(user["id"])
    if not m:
        return {"membership": None}
    today = today_ist()
    c0, c1 = cycle_window(m, today)
    ents = m.get("entitlements") or []
    names = {s["id"]: s async for s in db.services.find({"id": {"$in": [e["service_id"] for e in ents]}}, {"_id": 0, "id": 1, "name": 1, "unit_label": 1})}
    rows = [b async for b in db.bookings.find({"membership_id": m["id"], "covered": True, "date": {"$gte": c0.isoformat(), "$lte": c1.isoformat()}, **active_booking_filter()},
                                              {"_id": 0, "service_id": 1, "date": 1, "slot": 1, "status": 1, "code": 1})]
    items, chips = [], []
    for e in ents:
        s = names.get(e["service_id"], {})
        vpm = float(e.get("visits_per_month") or 0)
        planned = max(1, math.ceil(vpm)) if vpm > 0 else 0
        mine = sorted((b for b in rows if b["service_id"] == e["service_id"]), key=lambda b: (b["date"], b["slot"]))
        done = sum(1 for b in mine if b["status"] == "completed")
        booked = len(mine) - done
        state = "used" if planned and done >= planned else "scheduled" if mine else "none"
        remaining = max(0, planned - len(mine))
        unit = unit_text(int(e.get("units_per_visit") or 1), e.get("unit_label") or s.get("unit_label") or "unit")
        chips.append(unit)
        items.append({"service_id": e["service_id"], "name": e.get("name") or s.get("name") or "Service", "units": int(e.get("units_per_visit") or 1), "unit_text": unit,
                      "frequency": freq_label(vpm), "visits_per_month": vpm, "planned": planned, "done": done, "booked": booked, "state": state, "remaining": remaining, "can_book": m["status"] == "active" and remaining > 0,
                      "visits": [{"date": b["date"], "slot": b["slot"], "status": b["status"], "code": b.get("code")} for b in mine]})
    credits = await addon_credits(m)
    hh = await db.households.find_one({"id": m.get("household_id")}, {"_id": 0, "name": 1, "bathrooms": 1, "kitchens": 1})
    return {"membership": {"plan_name": (m.get("plan_snapshot") or {}).get("name"), "status": m["status"], "start_date": m["start_date"], "end_date": m["end_date"],
                           "cycle_start": c0.isoformat(), "cycle_end": c1.isoformat(), "days_left_in_cycle": max(0, (c1 - today).days),
                           "chips": chips[:6], "items": items, "addon_credits": credits if credits["per_month"] else None,
                           "visits_to_book": sum(i["remaining"] for i in items if i["can_book"]),
                           "all_done": bool(items) and all(i["state"] == "used" for i in items if i["planned"]),
                           "home": {"name": (hh or {}).get("name"), "bathrooms": (hh or {}).get("bathrooms"), "kitchens": (hh or {}).get("kitchens")}}}


@included_router.get("/included")
async def my_included(user: dict = Depends(current_user)):
    return await build(user)
