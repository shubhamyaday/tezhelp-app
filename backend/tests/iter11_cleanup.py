# Iteration 11 (in-session login -> poster upload) cleanup: soft-delete the 3 orphan uploads by exact id, verify Bathroom Care poster untouched
from dotenv import dotenv_values
from pymongo import MongoClient
_env = dotenv_values("/app/backend/.env")
db = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]
UIDS = ["6c4b87b2-f078-40aa-a20c-713bdba24742", "006f4cca-7958-47e0-934c-f4e70b5a7580", "d00f8c5c-1270-4449-9648-800e2ad55684"]
print("uploads soft-deleted", db.uploads.update_many({"id": {"$in": UIDS}}, {"$set": {"deleted": True}}).modified_count)
print("Bathroom Care image", db.services.find_one({"name": "Bathroom Care"}, {"_id": 0, "image_url": 1}))
