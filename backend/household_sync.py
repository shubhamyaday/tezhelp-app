"""A booking keeps a copy of the home as it was when booked. When the home is later corrected (address approved, map pin added, access note changed),
visits that have not happened yet must follow, or the partner is sent to the old or incomplete address."""
FIELDS = ("name", "flat", "society", "address", "locality", "city", "pincode", "access_instructions", "preferences", "map_link", "lat", "lng")
UPCOMING = ("confirmed", "pending_payment")


async def sync_bookings(db, home_id: str) -> int:
    """Copy the home's current details into its upcoming bookings. Completed and cancelled visits keep what was true then."""
    h = await db.households.find_one({"id": home_id}, {"_id": 0})
    if not h:
        return 0
    changes = {f"household_snapshot.{k}": h.get(k) for k in FIELDS if k in h}
    if not changes:
        return 0
    res = await db.bookings.update_many({"household_id": home_id, "status": {"$in": list(UPCOMING)}}, {"$set": changes})
    return res.modified_count
