#!/usr/bin/env bash
# Switches TezHelp payments to Razorpay. Run ON THE SERVER. It asks for the keys with the typing hidden, so they never appear on screen,
# in your shell history or in any chat. It writes them to backend/.env, restarts the backend, and checks the keys really work.
set -euo pipefail
cd "${REPO_DIR:-$HOME/tezhelp-app}"
ENV=backend/.env
[ -f "$ENV" ] || { echo "Cannot find $ENV"; exit 1; }

read -r -p "Razorpay Key ID (starts with rzp_live_): " KEY_ID
read -r -s -p "Razorpay Key Secret (hidden): " KEY_SECRET; echo
read -r -s -p "Webhook secret (the one you type in the Razorpay webhook screen, hidden): " WH_SECRET; echo

case "$KEY_ID" in
  rzp_live_*) ;;
  rzp_test_*) echo "That is a TEST key. Real money will not move. Use the Live mode key."; read -r -p "Continue with the test key anyway? (yes/no) " a; [ "$a" = "yes" ] || exit 1 ;;
  *) echo "That does not look like a Razorpay key id."; exit 1 ;;
esac
[ -n "$KEY_SECRET" ] && [ -n "$WH_SECRET" ] || { echo "All three values are needed."; exit 1; }

echo "Checking the key with Razorpay..."
CODE=$(curl -s -o /dev/null -w "%{http_code}" -u "$KEY_ID:$KEY_SECRET" "https://api.razorpay.com/v1/orders?count=1")
[ "$CODE" = "200" ] || { echo "Razorpay refused the key (HTTP $CODE). Check the Key ID and Secret belong together and the account is activated. Nothing was changed."; exit 1; }
echo "Razorpay accepted the key."

cp "$ENV" "$ENV.bak.$(date +%Y%m%d%H%M%S)"
KEY_ID="$KEY_ID" KEY_SECRET="$KEY_SECRET" WH_SECRET="$WH_SECRET" python3 - "$ENV" <<'PY'
import os, sys
path = sys.argv[1]
want = {"RAZORPAY_KEY_ID": os.environ["KEY_ID"], "RAZORPAY_KEY_SECRET": os.environ["KEY_SECRET"], "RAZORPAY_WEBHOOK_SECRET": os.environ["WH_SECRET"]}
lines = [l for l in open(path).read().splitlines() if l.split("=", 1)[0].strip() not in list(want) + ["PAYMENTS_MODE"]]
lines += [f"{k}={v}" for k, v in want.items()]
open(path, "w").write("\n".join(lines) + "\n")
PY
chmod 600 "$ENV"

docker compose -f docker-compose.atlas.yml up -d --force-recreate backend
sleep 6
echo "--- Webhook check (should say Bad signature, which proves the webhook is reachable and protected):"
curl -s -X POST https://api.tezhelp.com/api/laundry/payments/webhook -H 'Content-Type: application/json' -d '{}' ; echo
echo "--- Backend:"
docker compose -f docker-compose.atlas.yml logs --tail=8 backend
echo
echo "Done. Next in the Razorpay dashboard: Settings > Webhooks > add https://api.tezhelp.com/api/laundry/payments/webhook"
echo "with events payment.captured and order.paid, and the same webhook secret you typed above."
