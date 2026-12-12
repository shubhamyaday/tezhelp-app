# Deploying

Pushing to `migration-prep` publishes automatically:

| What changed | What happens |
|---|---|
| `frontend/` or `legal/` | GitHub Actions builds the web app and publishes it to the `web-build` branch (`.github/workflows/web.yml`) |
| `backend/` | GitHub Actions runs `scripts/deploy/backend.sh` on the server (`.github/workflows/backend.yml`) |

## One-time setup

1. **Make a deploy key** (on your computer): `ssh-keygen -t ed25519 -f tezhelp_deploy -N ""`
2. **Allow it on the server:** append `tezhelp_deploy.pub` to `~/.ssh/authorized_keys` of the server user.
3. **Add three repository secrets** in GitHub, Settings, Secrets and variables, Actions:
   - `DEPLOY_HOST`: `168.144.17.20`
   - `DEPLOY_USER`: `root`
   - `DEPLOY_SSH_KEY`: the full contents of the private file `tezhelp_deploy`
4. **On the server,** make the scripts runnable once: `cd ~/tezhelp-app && git pull origin migration-prep && chmod +x scripts/deploy/*.sh`

Without the secrets the web build is still published to `web-build`; pull it by hand with `bash ~/tezhelp-app/scripts/deploy/web.sh`.
The backend is only deployed when the secrets are set; otherwise run `bash ~/tezhelp-app/scripts/deploy/backend.sh`.

The web folder on the server (`/var/www/tezhelp-app`) must be a clone of the `web-build` branch, as it is today.

## Switching on real payments (Razorpay)
On the server: `cd ~/tezhelp-app && git pull origin migration-prep && bash scripts/deploy/set_razorpay.sh`. It asks for the Live Key ID, Key Secret and a webhook secret (typing hidden), tests the key with Razorpay, saves them in `backend/.env` (a dated backup is kept) and restarts the backend. Then add the webhook in the Razorpay dashboard.
