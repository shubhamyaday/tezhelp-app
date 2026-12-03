#!/usr/bin/env bash
# Puts the latest published web build live. Run on the server (the CI does it over SSH, or run it by hand).
# app.tezhelp.com is served by Caddy straight from this folder, so there is nothing to restart.
set -euo pipefail
DIR="${WEB_DIR:-/var/www/tezhelp-app}"
cd "$DIR"
git fetch --quiet origin web-build
git reset --hard --quiet origin/web-build
echo "Web app is now at $(git log -1 --format='%h %s')"
