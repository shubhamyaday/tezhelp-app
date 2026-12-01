"""Pure rules of the Home Management Engine: no database, no network. Everything here is unit-tested.

Admin can override the numbers in `DEFAULTS` through the `home_engine` settings document; nothing about
pricing or membership benefits lives here (those stay on the plan).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

ROOM_TYPES = ["bathroom", "kitchen", "living_room", "bedroom", "balcony", "dining", "utility", "study", "other"]
ASSET_CATEGORIES = ["air_conditioner", "ro_purifier", "refrigerator", "washing_machine", "dishwasher", "microwave", "chimney",
                    "water_heater", "electrical", "other_appliance", "plumbing", "other"]
STEPS = ["basic", "layout", "bathrooms", "kitchen", "rooms", "assets", "preferences", "care_plan", "home_3d", "ready"]
STEP_LABELS = {"basic": "Basic details", "layout": "House layout", "bathrooms": "Bathrooms", "kitchen": "Kitchen", "rooms": "Rooms",
               "assets": "Appliances & assets", "preferences": "Home preferences", "care_plan": "Home care plan", "home_3d": "My Home view",
               "ready": "Ready for service"}

DEFAULTS: dict[str, Any] = {
    "weights": {"basic": 20, "layout": 20, "bathrooms": 20, "kitchen": 10, "assets": 20, "preferences": 10},
    "asset_intervals_days": {"air_conditioner": 180, "ro_purifier": 90, "refrigerator": 365, "washing_machine": 180, "dishwasher": 180,
                             "microwave": 365, "chimney": 90, "water_heater": 365, "electrical": 365, "other_appliance": 365,
                             "plumbing": 365, "other": 365},
    "maintenance_soon_days": 14,
    "layout_rooms_for_full_score": 3,
    "assets_for_full_score": 3,
    "inspection": {"days_ahead": 14, "times": ["10:00", "14:00"], "capacity_per_slot": 2, "duration_mins": 90,
                   "reschedule_cutoff_hours": 24, "max_reschedules": 2,
                   "required_sections": ["bathrooms", "kitchen", "maintenance"]},
    "reminders": {"enabled": True, "daily_cap_per_user": 2, "onboarding_after_days": 3, "profile_after_days": 7,
                  "inspection_unscheduled_after_days": 2, "low_visits_threshold": 1,
                  "types": {"onboarding_incomplete": True, "profile_incomplete": True, "inspection_not_scheduled": True,
                            "inspection_upcoming": True, "asset_due": True, "asset_overdue": True, "visits_low": True}},
}

BASIC_REQUIRED = ["name", "flat", "society", "locality", "pincode", "home_type", "size_sqft"]
BATH_ESSENTIAL = ["bathroom_type", "condition"]
KITCHEN_ESSENTIAL = ["kitchen_type", "condition"]


def merged(overrides: dict | None) -> dict:
    out: dict[str, Any] = {}
    for k, v in DEFAULTS.items():
        o = (overrides or {}).get(k)
        out[k] = {**v, **o} if isinstance(v, dict) and isinstance(o, dict) else v
    return out


def _filled(d: dict, keys: list[str]) -> float:
    ok = sum(1 for k in keys if str(d.get(k) if d.get(k) is not None else "").strip())
    return ok / len(keys) if keys else 1.0


def parts_fraction(hh: dict, profile: dict, rooms: list[dict], baths: list[dict], kitchens: list[dict], assets: list[dict], cfg: dict) -> dict[str, float]:
    """Each part as 0..1. A household with no profile yet simply scores 0 for the parts it hasn't filled."""
    basic_src = {**hh, **(profile.get("details") or {})}
    expected_baths = max(1, int(hh.get("bathrooms") or 1))
    living = [r for r in rooms if r.get("type") not in ("bathroom", "kitchen")]
    kitchen_ok = max((_filled(k, KITCHEN_ESSENTIAL) for k in kitchens), default=0.0)
    prefs = profile.get("details") or {}
    return {
        "basic": _filled(basic_src, BASIC_REQUIRED),
        "layout": min(1.0, len(living) / max(1, cfg["layout_rooms_for_full_score"])),
        "bathrooms": min(1.0, sum(_filled(b, BATH_ESSENTIAL) for b in baths) / expected_baths),
        "kitchen": kitchen_ok,
        "assets": min(1.0, len(assets) / max(1, cfg["assets_for_full_score"])),
        "preferences": _filled({**hh, **prefs}, ["service_hours", "preferred_contact", "access_instructions"]),
    }


def completion_score(parts: dict[str, float], weights: dict[str, int]) -> int:
    total = sum(weights.values()) or 1
    return round(sum(parts.get(k, 0.0) * w for k, w in weights.items()) / total * 100)


def step_statuses(parts: dict[str, float], rooms: list[dict], care_plan: dict | None, ready: bool) -> dict[str, str]:
    done = lambda f: "done" if f >= 0.999 else ("started" if f > 0 else "todo")  # noqa: E731
    rooms_other = [r for r in rooms if r.get("type") not in ("bathroom", "kitchen")]
    out = {"basic": done(parts["basic"]), "layout": done(parts["layout"]), "bathrooms": done(parts["bathrooms"]),
           "kitchen": done(parts["kitchen"]), "rooms": "done" if len(rooms_other) >= 1 else "todo",
           "assets": done(parts["assets"]), "preferences": done(parts["preferences"]),
           "care_plan": "done" if care_plan else "todo", "home_3d": "done" if rooms else "todo", "ready": "done" if ready else "todo"}
    return out


def next_service_on(last_service_on: str | None, installed_on: str | None, interval_days: int | None) -> str | None:
    """Next suggested maintenance = last service + interval. With no service on record, count from installation."""
    base = last_service_on or installed_on
    if not base or not interval_days:
        return None
    try:
        return (date.fromisoformat(base) + timedelta(days=int(interval_days))).isoformat()
    except ValueError:
        return None


def maintenance_state(next_on: str | None, today: date, soon_days: int) -> str:
    if not next_on:
        return "unknown"
    d = (date.fromisoformat(next_on) - today).days
    return "overdue" if d < 0 else ("soon" if d <= soon_days else "ok")


def lifecycle(membership_status: str, tier: str, inspection: dict | None, ready: bool, parts: dict[str, float],
              home_setup_started: bool) -> str:
    """Membership state and household readiness are different things; this is the single customer-facing label."""
    if membership_status in ("cancelled", "expired", "suspended", "paused"):
        return {"paused": "suspended"}.get(membership_status, membership_status)
    if ready:
        return "operational"
    if tier == "gold" and not (inspection and inspection.get("status") == "completed"):
        return "inspection_scheduled" if inspection and inspection.get("status") in ("scheduled", "in_progress") else "inspection_pending"
    return "home_profile_pending" if home_setup_started else "onboarding_pending"


def readiness(*, membership: dict | None, household: dict | None, parts: dict[str, float], tier: str, inspection: dict | None,
              has_entitlements: bool, has_recurring: bool, recurring_required: bool, service_hours: bool) -> dict:
    """The operational-readiness checklist from the brief. Premium never needs a physical inspection; Gold does."""
    address_ok = bool(household) and all(str((household or {}).get(k) or "").strip() for k in ("flat", "society", "locality", "pincode"))
    needs_inspection = tier == "gold"
    items = [
        ("membership_active", "Membership is active", bool(membership) and membership.get("status") == "active"),
        ("household_exists", "Household record exists", bool(household)),
        ("address_complete", "Address is complete", address_ok),
        ("profile_minimum", "Home profile has the minimum details", parts["basic"] >= 0.999 and parts["bathrooms"] > 0),
        ("entitlements_configured", "Membership entitlements are configured", has_entitlements),
        ("recurring_configured", "Recurring services are configured", has_recurring or not recurring_required),
        ("inspection_done", "Home inspection completed (Gold)", (not needs_inspection) or bool(inspection and inspection.get("status") == "completed")),
        ("scheduling_preferences", "Scheduling preferences are available", service_hours),
    ]
    out = [{"key": k, "label": label, "ok": bool(ok)} for k, label, ok in items]
    return {"items": out, "ready": all(i["ok"] for i in out), "missing": [i["label"] for i in out if not i["ok"]]}


def build_care_plan(*, assets: list[dict], today: date, soon_days: int, included: list[dict], services: dict[str, dict],
                    in_plan_ids: set[str], recommendations: list[dict], bathrooms: int, has_kitchen: bool) -> list[dict]:
    """Suggestions only. Anything that costs money is `requires_consent: True` and is never booked or billed by the engine."""
    items: list[dict] = []
    for e in included:
        items.append({"kind": "included", "title": f"{e.get('name') or 'Included visit'}", "detail":
                      f"{e.get('visits_per_month', 1)} visit(s) a month are part of your membership", "service_id": e.get("service_id"),
                      "paid": False, "requires_consent": False})
    for a in assets:
        n = a.get("next_service_on")
        state = maintenance_state(n, today, soon_days)
        if state in ("overdue", "soon"):
            label = a.get("label") or a["category"].replace("_", " ")
            items.append({"kind": "maintenance", "title": f"Service your {label}", "due_on": n, "state": state, "asset_id": a["id"],
                          "detail": "Overdue" if state == "overdue" else "Coming up", "paid": True, "requires_consent": True})
    for s in services.values():
        if s["id"] in in_plan_ids or s.get("coming_soon") or not s.get("active", True):
            continue
        cat = (s.get("category") or "").lower()
        if cat == "bathroom" and bathrooms:
            items.append({"kind": "recommended", "title": f"{s['name']} for your {bathrooms} bathroom(s)", "service_id": s["id"],
                          "paid": True, "requires_consent": True, "detail": "Recommended from your home profile"})
        if cat == "kitchen" and has_kitchen:
            items.append({"kind": "recommended", "title": s["name"], "service_id": s["id"], "paid": True, "requires_consent": True,
                          "detail": "Recommended from your kitchen profile"})
    for r in recommendations:
        items.append({"kind": "recommended", "title": r["title"], "detail": r.get("detail", ""), "room_id": r.get("room_id"),
                      "paid": True, "requires_consent": True, "source": "inspection"})
    return items


def proposed_visit_date(prefs: dict, from_day: date, free_days: set[str]) -> str | None:
    """First day on/after `from_day` that matches the customer's preferred weekdays and has a free slot. None = needs a human."""
    wanted = set(prefs.get("weekdays") or range(7))
    for i in range(0, 21):
        d = from_day + timedelta(days=i)
        if d.weekday() in wanted and d.isoformat() in free_days:
            return d.isoformat()
    return None
