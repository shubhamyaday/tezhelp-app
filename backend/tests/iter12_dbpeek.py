# Iteration 12: read-only peek at partner/member state before testing
from datetime import datetime, timedelta, timezone
from dotenv import dotenv_values
from pymongo import MongoClient

_ENV = dotenv_values("/app/backend/.env")
DB = MongoClient(_ENV["MONGO_URL"])[_ENV["DB_NAME"]]
print("IST now", datetime.now(timezone(timedelta(hours=5, minutes=30))))
for u in DB.users.find({"role": "partner"}, {"_id": 0, "pin_hash": 0}):
    print("PARTNER", u["id"], u["name"], u["mobile"], u["status"], u.get("partner"))
for s in DB.services.find({}, {"_id": 0, "id": 1, "name": 1, "category": 1, "active": 1, "duration_mins": 1, "slot_capacity": 1}):
    print("SVC", s)
m = DB.users.find_one({"mobile": "+12015550142"}, {"_id": 0, "id": 1, "name": 1})
print("MEMBER", m)
print("HH", list(DB.households.find({"user_id": m["id"]}, {"_id": 0, "id": 1, "name": 1})))
print("MS", list(DB.memberships.find({"user_id": m["id"], "status": "active"}, {"_id": 0, "id": 1, "visits_total": 1, "end_date": 1, "entitlements": 1, "plan_snapshot.name": 1})))
s = DB.settings.find_one({}, {"_id": 0, "slot_times": 1, "slot_capacity": 1, "min_lead_hours": 1, "booking_days_ahead": 1})
print("SETTINGS", s)
for b in DB.bookings.find({"assigned_to": {"$nin": ["", None]}}, {"_id": 0, "id": 1, "code": 1, "date": 1, "slot": 1, "status": 1, "assigned_name": 1, "progress": 1}):
    print("ASSIGNED", b)
