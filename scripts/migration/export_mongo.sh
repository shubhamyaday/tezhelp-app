#!/usr/bin/env bash
# Take a complete copy of the database into one compressed file. Needs the MongoDB Database Tools (mongodump).
#   MONGO_URL=... DB_NAME=... ./scripts/migration/export_mongo.sh [outfile]
set -euo pipefail
: "${MONGO_URL:?set MONGO_URL}" "${DB_NAME:?set DB_NAME}"
OUT="${1:-tezhelp-$(date +%Y%m%d-%H%M).archive.gz}"
mongodump --uri="$MONGO_URL" --db="$DB_NAME" --archive="$OUT" --gzip
echo "Saved $OUT ($(du -h "$OUT" | cut -f1)). Keep it somewhere safe: it contains customer data."
