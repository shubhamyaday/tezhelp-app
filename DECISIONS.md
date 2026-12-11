# TezHelp laundry: build decisions

Built from the "Tezhelp platform build spec (final)" on the existing stack.

## Where we deviated, and why
- **Stack:** FastAPI + MongoDB + Expo (React Native / web), not NestJS + Postgres + Next.js. Same rules, same state machine, same ledger; only the tooling differs.
- **Login:** mobile + 4-digit PIN for everyone. No OTP, no DigiLocker. The 4-digit delivery code is still used at the door (customer code instead of a door photo).
- **Realtime:** the apps poll every 5-10 seconds instead of holding a WebSocket open.
- **Payments:** a mock gateway (hold, capture, release, refund, payout) that always succeeds. `MockGateway` in `ld_core.py` has the four calls a Razorpay adapter needs. The double-entry ledger is real and balanced.
- **Pro unlocks:** ironing unlocks at 200 points (Trusted), express at 600 (Star), or when ops switch them on in the Pros page.
- **Roles:** one admin role for now. The spec's Coordinator / Support / Finance split is not built. Every admin action is audit-logged.

## Not built yet (from the spec)
WhatsApp booking and notifications, masked calling (the apps show one TezHelp support number), ID check and training quiz and trial job for new Pros, payout provider, GST-grade invoices, referral edge cases (fraud checks), monthly points decay, push for the native apps (browser notifications only), full Hindi (key Pro and customer screens are translated), reports page, Lead Pro handling.

## Money rules in code
Prices, rates, cut-offs, slots, offer windows, credits and caps all come from `ld_config` (defaults in `DEFAULT_CONFIG`). Money is integer paise, weight integer grams, time UTC in the database and IST on screen.
