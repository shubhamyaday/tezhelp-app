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

## Laundry Pros: pincode service areas, exact address pin, Pro ID check (Dec 2026)
- **Service area is a pincode, not a society list.** A customer can book when at least one approved Pro works their pincode. If none does, the customer joins a waitlist for that pincode (`POST /api/laundry/waitlist`). The admin Areas screen shows where the waitlist is, which is where to recruit next.
- **Exact address and map pin are required** for customers and Pros (pincode, flat, address, landmark, lat/lng inside India). On the web the pin is set by moving a Leaflet/OpenStreetMap map under a fixed pin, and the map must be zoomed in before it can be confirmed. Native builds only have "pin my current location" for now.
- **Dispatch is by pincode only.** Offers show the Pro just the pincode and distance. The full address, landmark and a Google Maps link are shown only after she accepts. Distance (haversine) feeds the nearness score. If rounds 1-3 find nobody, an ops alert is raised and the order waits for manual assignment.
- **Admin assignment lists only approved Pros in the order's pincode**, each marked available or with the reason not (offline, on holiday, cannot iron or do express yet, no capacity). Assigning a Pro from another pincode is rejected by the API.
- **Pro ID check:** Aadhaar front, Aadhaar back and PAN front, taken with the camera or chosen from the gallery. Stored as private uploads (the public file URL returns 404). Only admins can open them, through an audit-logged endpoint. Approval is blocked until all three exist. This is a manual check of the photos; there is no automated Aadhaar/PAN verification.
- Removed the seeded societies (`ld_seed.py`) and the complexes admin screens.

## Pricing by TezHelp's share, and coupon limits (Dec 2026)
- **Admin sets the customer price per kg and the % TezHelp keeps.** The Pro rate is worked out from it and rounded to the nearest rupee per kg (for example 49% of Rs 69 gives the Pro Rs 35). Prices saved the old way (a fixed Pro rate) are converted to a % on read, so nothing changes in what Pros earn. Changes apply to new orders only.
- **Coupons** can be a flat amount or a % (with a maximum), with limits on total uses, uses per customer, total budget, minimum order, start and end dates, and first order only. Each use is recorded in `ld_coupon_uses`. The use is taken before the payment hold and the limits are checked again right after, so two people cannot both take the last use. A cancelled order releases its use and its money. A % coupon follows the real weight at weigh-in; a coupon with a budget never grows past what was reserved at booking.
- Codes are shown to customers only if marked "Show code to customers".

## Admin Overview, Revenue and Analytics (Dec 2026)
- **Revenue comes from the ledger**, so it always agrees with the Money ledger screen. Sales billed = the bill value of delivered orders. Pros' share = what Pros earned on them. TezHelp's share (commission) = the difference. TezHelp net revenue = commission less coupon discounts, credits given (late, referral, goodwill), refunds and claims paid. Tips are 100% the Pro's and are not TezHelp revenue.
- A period is the last N days in India time (Today, 7, 30, 90 or all time). The Overview and Revenue screens compare against the period just before.
- Breakdowns by service, pincode and Pro join ledger rows to their orders. Analytics covers orders, cancellations, on-time rate, ratings, time to find a Pro, repeat customers, busiest days and slots, coupon impact, and orders against Pros and waitlist by pincode.
