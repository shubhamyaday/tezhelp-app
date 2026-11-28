# Tez — TezHelp Household Care App (PRD)

## Original problem statement (summary)
Build "Tez", the customer app for TezHelp (tezhelp.com): household care membership platform starting with Bathroom Care.
Mobile + 4-digit PIN auth with OTP verification (self-registration, activation of admin-created accounts, PIN reset),
one-time booking (service → household → date/slot → add-ons → summary → payment → confirmation), membership purchase
(₹299/month + GST, 1 visit/month, complimentary Kitchen Care — all admin-editable), membership dashboard & entitlement-aware
booking, Tez concierge (members only, never books), proactive reminders, notifications (in-app + push), households,
profile, admin dashboard (customers, households, memberships, services, add-ons, bookings, CSV import, Tez settings).

## User choices
- Payments: Razorpay (keys NOT yet provided → payments return "not configured" honestly)
- OTP: Emergent-managed Clerk phone verification
- Tez: no AI — answers from real account data + handoff to a human on WhatsApp
- Notifications: in-app + phone push (push needs google-services.json + published build)
- Admin login: same mobile+PIN flow — 9028489568 / 3070 (env PRIMARY_ADMIN_MOBILE / PRIMARY_ADMIN_PIN)

## Architecture
- Backend FastAPI: `server.py` (auth, catalog, households, bookings, memberships, payments, notifications, Tez, seed),
  `admin.py` (admin APIs, reminders engine, CSV import), `core.py` (db, security, pricing, availability, entitlements, notify),
  `clerk_auth.py` (Clerk config/JWT verify), `push.py` (Emergent push relay)
- Auth: Clerk OTP → backend issues 15-min phone verification token → register / set-pin; sessions are HS256 JWT with
  session_version (logout/PIN reset invalidates), bcrypt PINs, lockout after 5 wrong PINs, rate limits, audit logs
- Razorpay Standard Checkout (WebView native / checkout.js web), server-side order + HMAC verify, idempotent orders,
  idempotent booking creation & membership activation, webhook reconciliation, admin refunds
- Entitlements computed server-side from covered bookings (cancelled/expired never consume); 15-min slot hold for unpaid bookings
- Frontend Expo Router: tabs Home / Book / Membership / Tez / Profile (NativeTabs on iOS 26+), booking wizard,
  membership checkout, bookings, households, notifications, settings, support/legal, admin dashboard (/admin)
- Brand: forest green #034C33, ivory, sage; Plus Jakarta Sans; official TH logo

## Implemented (2026-11-27)
- All flows above; admin CRUD + CSV preview/mapping/validation/partial import/logs/invites (WhatsApp share links)
- Reminder rules (visit due, upcoming booking, renewal, complimentary) with limits, templates, channels; runs every 30 min
- Testing: iteration 1 backend 20/20; iteration 2 UI fixes verified (session reload race fixed after)

## Backlog
- P0: Add Razorpay keys (test → live) to enable payments; add google-services.json for Android push; set WhatsApp concierge number in Admin → Tez & settings
- P1: Razorpay webhook secret in production; professional (staff) app for assigned visits; SMS invites
- P2: Kitchen care service when launched; ratings after visits; referral rewards

## Update 2026-11-27 — Tez mascot library
- Generated 15 consistent Tez butler poses (Gemini Nano Banana Pro, from user's reference crops), transparent PNG 1024px
- Full set + zip served at /api/mascot/tez_XX_name.png and /api/mascot/tez_mascot_pack.zip; 512px copies in frontend/assets/images/tez
- Used in app: login (welcome), booking confirmed, add-ons step, booking status today/in-progress/completed, membership promo, Tez concierge (locked + home entry), empty states (schedule, empty_state, tips, membership)
- Unused poses reserved for upcoming features: feedback, referral, offers, milestone

## Update 2026-11-27 — Auth rework
- OTP (Clerk) removed. Login = mobile OR email + 4-digit PIN. Registration has no OTP; duplicates (mobile/email, case-insensitive) blocked
- Admin-created accounts activate (and PINs reset) with a 6-digit code admin sends via WhatsApp/SMS (7-day expiry, 5 attempts)
- Google sign-in (Emergent-managed) for login + sign-up; new Google users complete mobile + PIN; Google users without PIN are prompted to create one
- Sessions effectively permanent (10y) — revoked only by logout, PIN reset or deactivation
- Lockout per account + client IP; backend split: auth_routes.py, tez.py, csv_import.py, seed.py
- Testing iteration 3: all fixes pass; per-account limit made per-client afterwards

## Razorpay payments + membership autopay (Nov 2026)
- Keys in backend env: RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET / RAZORPAY_WEBHOOK_SECRET (preview = test slot, production = live slot)
- One-time bookings and upfront memberships use Razorpay Orders; monthly-billed memberships use Razorpay Subscriptions (UPI Autopay/card/eMandate), total_count = commitment months (60 for 1-month open-ended)
- Endpoints: /api/memberships/autopay/verify, /api/memberships/autopay/cancel, webhook /api/webhooks/razorpay (also /api/payments/webhook)
- Webhook: subscription.charged activates/renews idempotently per payment id; halted/cancelled/completed update membership.autopay.status
- Server blocks manual renewal while autopay is active

## Simplified model + admin media (Nov 2026)
- Single ₹99/month TezHelp Membership (plan.simple, price_includes_gst, monthly autopay); old plans unpublished, custom builder disabled
- Non-members: flat platform fee (settings.platform_fee 49 + GST); members: service.member_price, no fee
- Tabs: Home, Services, Tez (membership), Bookings, Account; floating tab bar; Tez concierge at /tez
- Admin: 16:9 poster upload (Emergent Object Storage, /api/admin/uploads, served at /api/files/<id>), permanent delete for catalog items (archived copy in deleted_<entity>)
- App icon / adaptive icon / splash = TH monogram on #014B30

## Pre-launch additions (Nov 2026)
- Service reviews: customers rate completed visits; admin approves/hides (Admin → Reviews); approved ratings on service cards + booking wizard
- Payment history (/payments) with GST tax invoice PDFs (fpdf2), numbering TH/<FY>/<n>, CGST+SGST for UP PINs else IGST; business details in Admin → Settings
- Admin → Revenue: 6-month membership income, booking income, platform fees, active/autopay members
- Fixes: GST-inclusive plan total, member price clearing, plan item validation, GSTIN validation, Tez copy for ₹99 members, login rate limits relaxed for shared IPs

## Service partners (Nov 2026)
- Partners = users role "partner" (admin-set phone + 4-digit PIN, photo, categories, weekly hours, leave dates, online switch); partner app at /partner
- Slots = free partners of the service category working that window (fallback to settings slot_capacity if category has no partners)
- Auto-assign on confirmation (fewest jobs that day); admin reassign on confirmed bookings; reschedule re-checks assignment
- Partner steps strictly in order on job day: on the way → started → completed; before/after photos; customer sees partner card + progress
- Admin memberships list: due/renewal date, autopay, bookings, paid total
