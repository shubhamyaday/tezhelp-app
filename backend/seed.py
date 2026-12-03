"""Idempotent startup seed: settings, owner admin account, initial Bathroom Care service, add-on and membership plan."""
import os

from pymongo import ASCENDING, DESCENDING, IndexModel

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa


INDEXES: dict[str, list[IndexModel]] = {
    "users": [IndexModel([("id", ASCENDING)], unique=True, name="id"),
              IndexModel([("mobile", ASCENDING)], unique=True, name="mobile"),
              IndexModel([("email", ASCENDING)], unique=True, name="email_unique",
                         partialFilterExpression={"email": {"$type": "string"}})],
    "households": [IndexModel([("id", ASCENDING)], unique=True, name="id"), IndexModel([("user_id", ASCENDING)], name="user")],
    "services": [IndexModel([("id", ASCENDING)], unique=True, name="id")],
    "addons": [IndexModel([("id", ASCENDING)], unique=True, name="id")],
    "plans": [IndexModel([("id", ASCENDING)], unique=True, name="id")],
    "memberships": [IndexModel([("id", ASCENDING)], unique=True, name="id"), IndexModel([("user_id", ASCENDING)], name="user"),
                    IndexModel([("activation_order_id", ASCENDING)], unique=True, sparse=True, name="activation_order")],
    "bookings": [IndexModel([("id", ASCENDING)], unique=True, name="id"), IndexModel([("user_id", ASCENDING)], name="user"),
                 IndexModel([("date", ASCENDING), ("slot", ASCENDING)], name="date_slot"),
                 IndexModel([("idempotency_key", ASCENDING)], unique=True, sparse=True, name="idem")],
    "orders": [IndexModel([("id", ASCENDING)], unique=True, name="id"),
               IndexModel([("idempotency_key", ASCENDING)], unique=True, name="idem"),
               IndexModel([("razorpay_order_id", ASCENDING)], unique=True, sparse=True, name="rzp_order")],
    "notifications": [IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_time"),
                      IndexModel([("dedupe", ASCENDING)], sparse=True, name="dedupe")],
    "push_tokens": [IndexModel([("token", ASCENDING)], unique=True, name="token"), IndexModel([("user_id", ASCENDING)], name="user")],
    "vendor_payouts": [IndexModel([("vendor_id", ASCENDING), ("idempotency_key", ASCENDING)], unique=True, name="payout_idem")],
    "tez_messages": [IndexModel([("user_id", ASCENDING), ("created_at", ASCENDING)], name="user_time")],
    "webhook_events": [IndexModel([("event_id", ASCENDING)], unique=True, name="event")],
    "reviews": [IndexModel([("booking_id", ASCENDING)], unique=True, name="booking"), IndexModel([("service_id", ASCENDING), ("status", ASCENDING)], name="svc_status")],
    "invoices": [IndexModel([("payment_id", ASCENDING)], unique=True, name="payment")],
}


async def ensure_indexes() -> None:
    for collection, models in INDEXES.items():
        for model in models:
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:
                logger.error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)


async def seed():
    await get_settings()
    # The owner's admin account; any other seeded placeholder admin is deactivated.
    mobile = normalize_mobile(os.environ["PRIMARY_ADMIN_MOBILE"])
    pin = os.environ["PRIMARY_ADMIN_PIN"]
    admin = await db.users.find_one({"mobile": mobile})
    if not admin:
        await db.users.insert_one({"id": uid(), "name": "TezHelp Admin", "mobile": mobile, "email": None,
                                   "pin_hash": hash_pin(pin), "role": "admin", "status": "active",
                                   "source": "seed", "notif_prefs": {}, "session_version": 0, "created_at": now_iso()})
    elif not check_pin(pin, admin.get("pin_hash")) or admin.get("role") != "admin" or admin.get("status") != "active":
        await db.users.update_one({"id": admin["id"]}, {"$set": {"pin_hash": hash_pin(pin), "role": "admin", "status": "active"}})
    await db.users.update_many({"source": "seed", "role": "admin", "mobile": {"$ne": mobile}},
                               {"$set": {"status": "inactive"}, "$inc": {"session_version": 1}})
    if await db.services.count_documents({}) == 0:
        sid = uid()
        await db.services.insert_one({
            "id": sid, "name": "Bathroom Care", "category": "Bathroom",
            "description": "Professional bathroom care designed to keep bathrooms clean, hygienic and maintained.",
            "price": 338, "gst_rate": 18, "duration_mins": 60, "unit_label": "per bathroom",
            "image_url": "https://images.unsplash.com/photo-1754574741164-a41418029cfb?crop=entropy&cs=srgb&fm=jpg&q=85&w=1200",
            "includes": ["Machine-assisted scrubbing of floor & walls", "Toilet, basin & taps descaled and disinfected",
                         "Shower area, glass & fittings cleaned", "Mirror, cabinets & exhaust wiped"],
            "instructions": "Please keep the bathroom free of personal items and ensure water supply is available.",
            "active": True, "one_time_enabled": True, "min_lead_hours": 3, "slot_capacity": 0, "available_weekdays": [0, 1, 2, 3, 4, 5, 6],
            "blocked_dates": [], "sort": 1, "created_at": now_iso()})
        await db.addons.insert_one({"id": uid(), "name": "Deep stain treatment", "description": "Extra treatment for tough hard-water stains.",
                                    "price": 338, "gst_rate": 18, "duration_mins": 45, "max_qty": 4, "service_ids": [sid], "plan_ids": [],
                                    "member_only": False, "active": True, "sort": 1, "created_at": now_iso()})
        await db.plans.insert_one({
            "id": uid(), "name": "TezHelp Membership", "description": "Recurring bathroom care on a schedule that works for you.",
            "price": 299, "gst_rate": 18, "duration_days": 30, "billing_label": "month", "visits_per_cycle": 1,
            "included_service_ids": [sid], "complimentary": [{"name": "Kitchen Care", "description": "Complimentary kitchen care where available"}],
            "benefits": ["Priority slots", "Personal Tez concierge", "Consistent, trained professionals"],
            "terms": "Billed every 30 days in advance. Unused visits do not carry over to the next period.",
            "renewal_rule": "Renew from the Membership tab up to 7 days before it ends; new visits are added when you renew.",
            "renewal_window_days": 7, "cancel_cutoff_hours": 4, "reschedule_cutoff_hours": 4, "household_bound": True,
            "active": True, "sort": 1, "created_at": now_iso()})
    await migrate_simple_membership()


SIMPLE_BENEFITS = [
    "No Platform Fees — No additional TezHelp platform fee on your bookings.",
    "Member Prices — Get exclusive prices on selected services.",
    "Priority Booking — Priority access to booking slots, subject to availability.",
    "Home Care Convenience — Manage your household services in one place.",
]
COMING_SOON = [
    ("Kitchen Care", "Kitchen", "Deep-cleaned counters, sink, hob and cabinets."),
    ("Laundry", "Laundry", "Wash, dry and fold, picked up from your door."),
    ("Home Reset", "Home", "A full refresh of your home, room by room."),
    ("Cook Services", "Cooking", "Trained cooks for everyday home meals."),
]


async def migrate_simple_membership():
    """One-time move to a single ₹99/month membership; old plans are unpublished, existing members keep their snapshot."""
    s = await db.settings.find_one({"id": "global"})
    if s and s.get("simple_model_v1"):
        return
    if not await db.plans.find_one({"simple": True}):
        await db.plans.update_many({}, {"$set": {"active": False}})
        await db.plans.insert_one({
            "id": uid(), "simple": True, "name": "TezHelp Membership",
            "headline": "Your home deserves regular care.",
            "subheadline": "Become a member for ₹99/month and enjoy better prices, a simpler booking experience and no platform fees on every booking.",
            "description": "One simple membership for better prices and no platform fees.",
            "price": 99, "price_includes_gst": True, "gst_rate": 18, "duration_days": 30, "billing_label": "month",
            "billing": "monthly", "commitment_months": 1, "visits_per_cycle": 0, "included_service_ids": [], "items": [],
            "complimentary": [], "benefits": SIMPLE_BENEFITS, "household_bound": False,
            "terms": "₹99 (incl. GST) is charged every month by autopay — UPI, card or bank mandate — until you cancel. "
                     "Cancel anytime from the Membership tab; your benefits continue until the end of the month you've paid for. "
                     "Service bookings are paid separately.",
            "renewal_rule": "Renews automatically every month. Cancel anytime.",
            "renewal_window_days": 7, "cancel_cutoff_hours": 4, "reschedule_cutoff_hours": 4,
            "active": True, "sort": 0, "created_at": now_iso()})
    await db.services.update_many({"name": "Bathroom Care", "member_price": {"$exists": False}}, {"$set": {"member_price": 249}})
    n = await db.services.count_documents({})
    for i, (name, cat, desc) in enumerate(COMING_SOON):
        if not await db.services.find_one({"name": name}):
            await db.services.insert_one({"id": uid(), "name": name, "category": cat, "description": desc, "price": 0, "gst_rate": 18,
                                          "duration_mins": 60, "unit_label": "", "image_url": "", "includes": [], "instructions": "",
                                          "active": False, "coming_soon": True, "one_time_enabled": True, "min_lead_hours": 3,
                                          "slot_capacity": 0, "available_weekdays": [0, 1, 2, 3, 4, 5, 6], "blocked_dates": [],
                                          "sort": n + i + 1, "created_at": now_iso()})
    # First run only: older installs started on the single-membership model. After that the admin owns this switch (it must not be reset on every restart).
    if not (await db.settings.find_one({"id": "global"}) or {}).get("simple_model_v1"):
        await db.settings.update_one({"id": "global"}, {"$set": {"simple_model_v1": True, "custom_membership.enabled": False}}, upsert=True)
