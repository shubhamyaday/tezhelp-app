"""Helpers for moving TezHelp to another host: copying uploaded images between stores and proving a database copy is complete.

Nothing here deletes anything. Every step can be re-run safely.
"""
import hashlib
from datetime import datetime, timezone
from typing import Callable, Optional


async def copy_uploads(db, dst: str, get: Callable, put: Callable, dry_run: bool = False, limit: Optional[int] = None) -> dict:
    """Copy each image that isn't in `dst` yet. Reads it back from `dst` and compares checksums before marking it moved.

    get(store, path) -> bytes     put(store, path, data, content_type) -> path (both blocking, as in uploads.py)
    """
    out = {"total": 0, "already": 0, "copied": 0, "failed": [], "dry_run": dry_run}
    async for d in db.uploads.find({"deleted": {"$ne": True}}, {"_id": 0}):
        out["total"] += 1
        src = d.get("storage") or "emergent"
        if src == dst:
            out["already"] += 1
            continue
        if limit is not None and out["copied"] >= limit:
            continue
        if dry_run:
            out["copied"] += 1
            continue
        try:
            data = get(src, d["path"])
            if not data:
                raise ValueError("source file is empty")
            if d.get("size") and len(data) != int(d["size"]):
                raise ValueError(f"size {len(data)} does not match the recorded {d['size']}")
            path = put(dst, d["path"], data, d.get("content_type") or "image/jpeg")
            back = get(dst, path)
            if hashlib.sha256(back).digest() != hashlib.sha256(data).digest():
                raise ValueError("the copy read back from the new store does not match")
            await db.uploads.update_one({"id": d["id"], "storage": {"$in": [None, src]}}, {"$set": {"storage": dst, "path": path, "migrated_from": src,
                                                                                                    "migrated_at": datetime.now(timezone.utc).isoformat()}})
            out["copied"] += 1
        except Exception as e:  # noqa: BLE001
            out["failed"].append({"id": d["id"], "error": str(e)[:200]})
    return out


async def fingerprint(coll) -> tuple[int, str]:
    """(document count, an order-independent fingerprint of the document ids)."""
    n, acc = 0, 0
    async for d in coll.find({}, {"_id": 1}):
        n += 1
        acc ^= int(hashlib.sha1(str(d["_id"]).encode()).hexdigest()[:16], 16)
    return n, f"{acc:016x}"


async def compare_databases(src, dst, skip: tuple = ()) -> dict:
    """Same collections, same number of documents, same ids. `differences` is empty when the copy is complete."""
    diffs, checked = [], 0
    src_names = {c for c in await src.list_collection_names() if not c.startswith("system.") and c not in skip}
    dst_names = {c for c in await dst.list_collection_names() if not c.startswith("system.") and c not in skip}
    for c in sorted(src_names - dst_names):
        if await src[c].count_documents({}):
            diffs.append({"collection": c, "problem": "missing in the new database"})
    for c in sorted(src_names & dst_names):
        a, b = await fingerprint(src[c]), await fingerprint(dst[c])
        checked += 1
        if a[0] != b[0]:
            diffs.append({"collection": c, "problem": f"{a[0]} documents before, {b[0]} after"})
        elif a[1] != b[1]:
            diffs.append({"collection": c, "problem": "same number of documents but different ids"})
    return {"collections_checked": checked, "differences": diffs, "ok": not diffs}
