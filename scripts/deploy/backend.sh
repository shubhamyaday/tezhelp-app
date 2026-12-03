#!/usr/bin/env bash
# Pulls the latest backend code and rebuilds it. Run on the server (the CI does it over SSH, or run it by hand).
set -euo pipefail
cd "${REPO_DIR:-$HOME/tezhelp-app}"
git fetch --quiet origin migration-prep
git checkout --quiet migration-prep
git reset --hard --quiet origin/migration-prep
docker compose -f docker-compose.atlas.yml up -d --build backend
sleep 5
docker compose -f docker-compose.atlas.yml ps backend
docker compose -f docker-compose.atlas.yml logs --tail=15 backend
echo "Backend is now at $(git log -1 --format='%h %s')"
