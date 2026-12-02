# Moving TezHelp off Emergent

Everything here is additive: the app keeps running on Emergent until you flip the switch, and each step can be undone.

## What depends on Emergent today, and the replacement

| Piece | Replacement | Status |
|---|---|---|
| Hosting + MongoDB | Any VPS/cloud with Docker (`docker-compose.yml`), MongoDB Atlas, or both | Ready |
| Image storage | S3-compatible bucket (`STORAGE_BACKEND=s3`), `copy_uploads.py` moves old images | Ready, untested against a real bucket |
| Google sign-in | Your own Google Cloud OAuth client (`GOOGLE_*` env, `EXPO_PUBLIC_GOOGLE_AUTH=own`) | Ready, untested against real Google |
| Push | Firebase (already done) | Done |
| AI (Tez) | Your `ANTHROPIC_API_KEY` | Already yours |
| Payments | Your Razorpay keys | Already yours |

## The one decision that matters first: the backend address

Mobile apps have the backend URL baked in at build time. Today it is an Emergent address. If your next build points at a domain you own
(e.g. `https://api.yourdomain.com`), you can later move the backend anywhere by changing DNS, with no app update and no waiting on store review.
**Do this before anything else**: point `api.yourdomain.com` at the current Emergent backend (if Emergent supports a custom domain on your plan) or at the new
server, and ship the next mobile build with `EXPO_PUBLIC_BACKEND_URL=https://api.yourdomain.com`. Users on old builds keep using the Emergent address, so keep Emergent
running until old builds have faded out, or until you have forced an update.

## Steps

1. **Stand up the new stack** (staging first). `cp backend/.env.example backend/.env`, fill it in, `docker compose up -d`. Set `JWT_SECRET` to the *same* value as production,
   so existing logins keep working after cutover.
2. **Google project**: create an OAuth client (type Web). Authorized redirect URI = `GOOGLE_REDIRECT_URI`. Put the id/secret in `.env`. For mobile builds add
   `tez://` to `GOOGLE_ALLOWED_REDIRECTS`; for the web app add its origin with a trailing slash. Build with `EXPO_PUBLIC_GOOGLE_AUTH=own`.
   Old builds keep signing in through Emergent as long as it runs.
3. **Copy the data**: `scripts/migration/export_mongo.sh` against production, `import_mongo.sh` into the new empty database, then
   `verify_data.py <old url> <old db> <new url> <new db>` until it prints `"ok": true`. Rehearse this on staging at least once, and time it.
4. **Copy the images**: `copy_uploads.py --dry-run`, then for real. Set `STORAGE_BACKEND=s3` on the new backend. Old and new images both keep working during the move.
5. **Test on staging** with a staging build: sign in with email PIN and Google, upload an image, book, pay with Razorpay test keys, trigger a push, open the admin.
6. **Cutover** (pick a quiet hour): stop writes on Emergent (put it in maintenance or stop its backend), take a final export, import, run `verify_data.py`, run `copy_uploads.py` again for images added since,
   then switch DNS for `api.yourdomain.com` to the new server. Update the Razorpay webhook URL and any other third-party callbacks.
7. **Rollback**: point DNS back at Emergent. Nothing there was deleted. Anything written on the new side after cutover would need copying back, so keep the window short and decide go/no-go early.
8. **Afterwards**: keep Emergent untouched for at least two weeks, take daily database backups on the new host (`export_mongo.sh` from a cron job, stored off-server), then retire Emergent.

## Things to know

* **One backend instance.** The reminder, vendor, partner and Tez-agent loops run inside the backend process. If you run more than one copy, set `BACKGROUND_JOBS=false` on all but one,
  otherwise every reminder and agent action happens twice.
* **Bundle id** stays `com.emergent.tezhelpcare.u1pups`. Changing it creates a different app in the stores.
* **Backups are now your job.** Emergent's database was managed for you; on your own server nothing is backed up until you set it up. Use Atlas (managed, automatic backups) if you don't want to run that yourself.
* **Not yet proven**: the S3 backend and the Google flow are tested with fakes, not against real Google or a real bucket; run step 5 before trusting them. `emergentintegrations` and the Emergent-hosted `litellm` wheel are removed from `requirements.txt`
  (nothing imports them and the install resolves), so a fresh install no longer reaches Emergent's servers.
* `TE_OPS_*` / `TE_PUBLIC_BASE_URL` env values, if set, may still contain Emergent addresses. Check them when you copy settings across.
