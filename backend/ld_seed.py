"""First-run data: a demo society in Gurugram so the app has somewhere to book. Idempotent."""
try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C

SOCIETIES = [("DLF Regal Gardens", ["A", "B", "C", "D"], 28.4595, 77.0266), ("Nirvana Country", ["Tower 1", "Tower 2", "Tower 3"], 28.4089, 77.0390)]


async def seed():
    db = C._db()
    if await db.ld_complexes.count_documents({}):
        return
    for name, towers, lat, lng in SOCIETIES:
        await db.ld_complexes.insert_one({"id": uid(), "name": name, "city": "Gurugram", "towers": towers, "lat": lat, "lng": lng, "live": True})
    await db.ld_config.update_one({"id": "global"}, {"$setOnInsert": {"id": "global"}}, upsert=True)
