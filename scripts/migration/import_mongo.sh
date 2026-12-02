#!/usr/bin/env bash
# Load an export into the NEW database (never the live one by mistake: it refuses if the target already has data).
#   NEW_MONGO_URL=... NEW_DB_NAME=... OLD_DB_NAME=... ./scripts/migration/import_mongo.sh file.archive.gz
set -euo pipefail
: "${NEW_MONGO_URL:?set NEW_MONGO_URL}" "${NEW_DB_NAME:?set NEW_DB_NAME}" "${OLD_DB_NAME:?set OLD_DB_NAME (the name it had in the export)}"
FILE="${1:?give the .archive.gz file}"
EXISTING=$(mongosh "$NEW_MONGO_URL/$NEW_DB_NAME" --quiet --eval 'db.getCollectionNames().length')
if [ "$EXISTING" != "0" ]; then echo "The target database '$NEW_DB_NAME' already has $EXISTING collections. Use an empty one." >&2; exit 1; fi
mongorestore --uri="$NEW_MONGO_URL" --archive="$FILE" --gzip --nsFrom="$OLD_DB_NAME.*" --nsTo="$NEW_DB_NAME.*"
echo "Restored. Now run scripts/migration/verify_data.py to confirm nothing is missing."
