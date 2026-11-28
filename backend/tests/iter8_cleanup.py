# Cleanup of iteration-8 UI test data by exact ids (soft-delete uploads, remove deleted_services archive copies)
from dotenv import dotenv_values
from pymongo import MongoClient
_env = dotenv_values("/app/backend/.env")
db = MongoClient(_env["MONGO_URL"])[_env["DB_NAME"]]
SIDS = ["13c2aeed-4a44-47d3-80e5-069774e4d815", "a7aa230b-598b-43ea-a126-efb1f882d473"]
UIDS = ["5ed9487a-4862-4c2c-90f4-8cf08b4a8f9f", "212985ed-aec5-4f5c-a516-c6e344541b1b", "11f39469-3fa3-480e-9c03-a2b74d1296e5", "5c039ebb-aebe-4157-8539-669f1ad1395a"]
print("services left", db.services.count_documents({"id": {"$in": SIDS}}))
print("archive removed", db.deleted_services.delete_many({"id": {"$in": SIDS}}).deleted_count)
print("uploads soft-deleted", db.uploads.update_many({"id": {"$in": UIDS}}, {"$set": {"deleted": True}}).modified_count)
bc = db.services.find_one({"name": "Bathroom Care"}, {"_id": 0, "image_url": 1})
print("Bathroom Care image", bc)
