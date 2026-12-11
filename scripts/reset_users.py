"""Remove every non-admin user and all of their data, so the same mobile numbers can register again.

Keeps: admin users, settings and prices (config), the order-number counter is reset.
Removes: customers, Laundry Pros, orders, offers, claims, ledger, waitlist, alerts, notifications, sessions,
and every uploaded photo not owned by an admin (this includes Pros' Aadhaar/PAN photos, also deleted from file storage when possible).

Run it inside the backend container so it uses the real database:
  docker exec -i tezhelp-app-backend-1 python - < scripts/reset_users.py            # dry run: only counts
  docker exec -i tezhelp-app-backend-1 python - --yes < scripts/reset_users.py      # really deletes
(There is no way to undo this. Take a backup first.)
"""
import asyncio, os, sys
from motor.motor_asyncio import AsyncIOMotorClient

YES = "--yes" in sys.argv
# Collections that belong to customers and Pros. Emptied completely.
WIPE = ["ld_pros", "ld_customers", "ld_orders", "ld_offers", "ld_claims", "ld_ledger", "ld_order_events", "ld_alerts",
        "ld_waitlist", "ld_points", "ld_client_events", "notifications", "google_sessions", "slot_locks"]


async def main():
    db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    admins = [u async for u in db.users.find({"role": "admin"}, {"_id": 0, "id": 1, "name": 1, "mobile": 1})]
    if not admins:
        sys.exit("No admin user found. Stopping so you are not locked out.")
    admin_ids = [a["id"] for a in admins]
    print("Keeping admins:", [(a.get("name"), a.get("mobile")) for a in admins])
    others = await db.users.count_documents({"role": {"$ne": "admin"}})
    print(f"users to delete: {others}")
    for c in WIPE:
        print(f"{c}: {await db[c].count_documents({})}")
    ups = [u async for u in db.uploads.find({"owner_id": {"$nin": admin_ids}}, {"_id": 0, "id": 1, "path": 1, "storage": 1})]
    print(f"uploads to delete: {len(ups)}")
    if not YES:
        print("\nDry run only. Nothing was deleted. Add --yes to delete.")
        return
    for u in ups:   # remove the files themselves when they live in S3/R2
        if (u.get("storage") or "") not in ("", "emergent"):
            try:
                import uploads as U
                U._s3_client().delete_object(Bucket=os.environ["S3_BUCKET"], Key=u["path"])
            except Exception as e:
                print("could not delete file", u.get("path"), e)
    await db.uploads.delete_many({"owner_id": {"$nin": admin_ids}})
    await db.users.delete_many({"role": {"$ne": "admin"}})
    for c in WIPE:
        await db[c].delete_many({})
    await db.counters.delete_many({"id": "ld_order"})
    print("\nDone. Admins kept:", len(admins))

asyncio.run(main())
