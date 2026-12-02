#!/usr/bin/env python3
"""Copy uploaded images from Emergent storage to your own S3-compatible bucket.

  cd backend
  MONGO_URL=... DB_NAME=... EMERGENT_LLM_KEY=... S3_BUCKET=... S3_ACCESS_KEY_ID=... S3_SECRET_ACCESS_KEY=... \
      python ../scripts/migration/copy_uploads.py --dry-run        # see what would move
  ... python ../scripts/migration/copy_uploads.py                  # move it

Safe to re-run. Source files are never deleted. Each copy is read back and checksummed before it is marked moved.
Run it while the old app is still live, then again right after cutover to catch images uploaded in between.
"""
import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "backend"))

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

import migration_tools as M  # noqa: E402
import uploads as U  # noqa: E402


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    if not a.dry_run and not os.environ.get("S3_BUCKET"):
        sys.exit("Set S3_BUCKET (and S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY, S3_ENDPOINT_URL for non-AWS stores) first.")
    db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    out = await M.copy_uploads(db, "s3", U.get_object, U.put_object, dry_run=a.dry_run, limit=a.limit)
    print(json.dumps(out, indent=2))
    if out["failed"]:
        sys.exit(1)


asyncio.run(main())
