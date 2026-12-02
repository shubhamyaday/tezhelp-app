#!/usr/bin/env python3
"""Load tezhelp-export.jsonl.gz (from POST /api/admin/export-db) into a NEW, EMPTY database, then verify the counts.

  MONGO_URL=... python scripts/migration/import_export.py tezhelp-export.jsonl.gz NEW_DB_NAME

Refuses to touch a database that already has collections. Point the backend at the new database afterwards (DB_NAME) and restart it.
"""
import gzip
import json
import os
import sys

from bson import json_util
from pymongo import MongoClient


def load(path, db):
    """Returns (summary, problems). Raises SystemExit-worthy errors as ValueError."""
    if db.list_collection_names():
        raise ValueError(f"'{db.name}' already has data. Use a new, empty database name.")
    counts, manifest, batch, cur = {}, None, [], None

    def flush():
        nonlocal batch
        if batch:
            db[cur].insert_many(batch, ordered=False)
            batch = []

    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            row = json_util.loads(line)
            if "manifest" in row:
                manifest = row["manifest"]
                continue
            if row["c"] != cur:
                flush()
                cur = row["c"]
            batch.append(row["d"])
            counts[cur] = counts.get(cur, 0) + 1
            if len(batch) >= 500:
                flush()
    flush()
    if manifest is None:
        raise ValueError("The file has no manifest line: it was cut off. Download it again.")
    bad = [f"{c}: expected {n}, found {db[c].count_documents({}) if n else 0}" for c, n in manifest.items() if (db[c].count_documents({}) if n else 0) != n]
    return {"collections": len(manifest), "documents": sum(manifest.values())}, bad


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        summary, bad = load(sys.argv[1], MongoClient(os.environ["MONGO_URL"])[sys.argv[2]])
    except ValueError as e:
        sys.exit(str(e))
    print(json.dumps({**summary, "problems": bad}, indent=2))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
