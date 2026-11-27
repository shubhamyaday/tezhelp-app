# One-off: remove TEST users left by an interrupted test run (by mobile -> id)
import sys
from dotenv import dotenv_values
from pymongo import MongoClient
ENV = dotenv_values("/app/backend/.env")
db = MongoClient(ENV["MONGO_URL"])[ENV["DB_NAME"]]
for mobile in sys.argv[1:]:
    for u in db.users.find({"mobile": mobile, "role": {"$ne": "admin"}}):
        uid = u["id"]
        print("removing", mobile, uid, u.get("name"))
        for c in ["bookings", "memberships", "households", "notifications", "tez_messages", "tez_handoffs"]:
            db[c].delete_many({"user_id": uid})
        db.users.delete_one({"id": uid})
