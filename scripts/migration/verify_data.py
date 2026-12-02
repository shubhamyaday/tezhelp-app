#!/usr/bin/env python3
"""Check that a copy of the database is complete: every collection present, same document counts, same ids.

  python scripts/migration/verify_data.py "$OLD_MONGO_URL" old_db_name "$NEW_MONGO_URL" new_db_name

Exit code 0 means identical. Run it after restoring, and again after cutover.
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "backend"))

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

import migration_tools as M  # noqa: E402


async def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    old = AsyncIOMotorClient(sys.argv[1])[sys.argv[2]]
    new = AsyncIOMotorClient(sys.argv[3])[sys.argv[4]]
    out = await M.compare_databases(old, new)
    print(json.dumps(out, indent=2))
    sys.exit(0 if out["ok"] else 1)


asyncio.run(main())
