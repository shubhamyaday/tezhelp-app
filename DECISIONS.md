# TezHelp laundry: build decisions

Built from the "Tezhelp platform build spec (final)" on the existing stack.

## Where we deviated, and why
- **Stack:** FastAPI + MongoDB + Expo (React Native / web), not NestJS + Postgres + Next.js. Same rules, same state machine, same ledger; only the tooling differs.
- **Login:** mobile + 4-digit PIN for everyone. No OTP, no DigiLocker. The 4-digit delivery code is still used at the door (customer code instead of a door photo).
- **Realtime:** the apps poll every 5-10 seconds instead of holding a WebSocket open.
- **Payments:** wallet top-ups go through Razorpay (`ld_pay.py`). Pro payouts are manual (see Manual Pro payouts). The double-entry ledger is real and balanced.
- **Pro unlocks:** ironing unlocks at 200 points (Trusted), express at 600 (Star), or when ops switch them on in the Pros page.
- **Roles:** one admin role for now. The spec's Coordinator / Support / Finance split is not built. Every admin action is audit-logged.

## Not built yet (from the spec)
WhatsApp booking and notifications, masked calling (the apps show one TezHelp support number), ID check and training quiz and trial job for new Pros, automatic payout provider (payouts are manual), GST-grade invoices, referral edge cases (fraud checks), monthly points decay, push for the native apps (browser notifications only), full Hindi (key Pro and customer screens are translated), reports page, Lead Pro handling.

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
- **Admin sets the customer price per kg and the % TezHelp keeps.** The Pro gets exactly (100 − TezHelp %) of the order price before coupons, worked out on the whole order and rounded only to the paisa (75% of Rs 69 is Rs 51.75 a kg; a 5 kg order pays the Pro Rs 258.75, never 75.4%). The old rule rounded the per-kg rate to a whole rupee, which drifted the share (Rs 69 at 75% paid Rs 52 = 75.36%). Orders already in flight keep the earning stored on them; coupons are TezHelp's cost and never reduce the Pro's share. Prices saved the old way (a fixed Pro rate) are converted to a % on read, so nothing changes in what Pros earn. Changes apply to new orders only.
- **Coupons** can be a flat amount or a % (with a maximum), with limits on total uses, uses per customer, total budget, minimum order, start and end dates, and first order only. Each use is recorded in `ld_coupon_uses`. The use is taken before the payment hold and the limits are checked again right after, so two people cannot both take the last use. A cancelled order releases its use and its money. A % coupon follows the real weight at weigh-in; a coupon with a budget never grows past what was reserved at booking.
- Codes are shown to customers only if marked "Show code to customers".

## Admin Overview, Revenue and Analytics (Dec 2026)
- **Revenue comes from the ledger**, so it always agrees with the Money ledger screen. Sales billed = the bill value of delivered orders. Pros' share = what Pros earned on them. TezHelp's share (commission) = the difference. TezHelp net revenue = commission less coupon discounts, credits given (late, referral, goodwill), refunds and claims paid. Tips are 100% the Pro's and are not TezHelp revenue.
- A period is the last N days in India time (Today, 7, 30, 90 or all time). The Overview and Revenue screens compare against the period just before.
- Breakdowns by service, pincode and Pro join ledger rows to their orders. Analytics covers orders, cancellations, on-time rate, ratings, time to find a Pro, repeat customers, busiest days and slots, coupon impact, and orders against Pros and waitlist by pincode.

## Wallet-first payments (no hold)
- Nothing is held on a card. A customer's wallet is the ledger account `cust_credit:<customer>`. Razorpay money only ever goes INTO the wallet (`topup`); orders, extra payments and tips are paid FROM it. Refunds and credits go back into it.
- Booking takes exactly the estimate from the wallet (`order_pay`, held in `order_paid:<order>`). If the wallet is short the app tops up the shortfall through Razorpay, verifies it, then books. The API itself answers 402 "Add Rs N to your wallet" and never books on credit.
- After weighing, `settle_weighing` compares paid with the final amount. Lighter: the difference goes straight to the wallet (`settle_refund`). Heavier: the order gets `balance_due`, the customer is notified and sees a "Pay now" banner (wallet, topping up the gap if needed). The Pro cannot start delivery (409) until it is paid or an admin waives it (`waive-due`, TezHelp absorbs it as a marketing cost). `deliver_by` moves out by the wait so the Pro is not marked late.
- Cancel, late-express refund and admin refunds all land in the wallet. Top-up presets are Rs 100, 200, 500, 1,000, 2,000, 5,000, 10,000 or any amount from Rs 1 to Rs 50,000.
- Razorpay (`backend/ld_pay.py`): orders created server-side, payment signature checked with the key secret, webhook (`payment.captured`, `order.paid`) checked with its own secret. Crediting is idempotent (one intent, one credit) so the browser callback and the webhook can both fire. `PAYMENTS_MODE=mock` is for tests only. With no keys and no mock mode, payment endpoints answer 503 so a missing key can never give free orders.
- Native apps have no checkout yet; adding money is web-only for now.

## Order chat (customer and Pro)
- One chat per order, in `backend/ld_chat.py`. It opens when a Pro is assigned and stays open through assigned, picked up, washing, ready and out for delivery. It closes at delivery or cancel and stays readable afterwards. If a Pro hands the job back, it closes until a new Pro is assigned.
- Either side can start. Text up to 1,000 characters, up to 6 photos per message (camera or gallery, several at once). Photos are stored like other order photos (unguessable file id, not private).
- Reply promise: 60 minutes. The Pro sees an amber banner with minutes left, red once late; the customer sees "will reply by <time>". The Pro gets a reminder at 45 minutes, and at 60 minutes an admin alert "Slow chat reply" is raised. Each Pro reply stores how long it took and shows "Replied in N min".
- Admins can open and read any chat from the order sheet but cannot write in it. Chat photos and text are not scanned for phone numbers; calls still go through the masked number.

## Policy pages, refund policy and sign-up agreement
- The "Unmatched Route" came from the footer linking to `/privacy.html` and `/terms.html` while CI published the pages only under `/legal/`. `frontend/scripts/brand-head.js` now copies `legal/*.html` to the site root and `/legal/` on every build. The app also has routes `/privacy`, `/terms`, `/refund` and a `+not-found` screen that shows an in-app summary for any policy address, so a policy link never ends in an error page.
- Refund Policy added (`legal/refund.html`, `refund_text` in app config). Refunds go to the TezHelp wallet; unspent wallet money goes back to the original payment method on request within 5 to 7 working days (a promise to confirm with finance). Terms section 7 now points to it.
- Sign-up needs a ticked box for Terms, Privacy and Refund Policy (customer and Pro). The server refuses sign-up without `accept_terms` and stores `terms_accepted_at` and `terms_version` (`LEGAL_VERSION` in core.py) on the user. Bump the version when the policies change materially.

## Editable policy pages (admin "Policies")
- Terms, Privacy, Refund (and any page the admin adds) live in the `ld_policies` collection as a draft plus a published version, with the last 50 published versions kept. Saving a draft never changes the live page; Publish does (with a note and an effective date). Old versions can be copied back into the draft.
- Text is a small Markdown (headings, paragraphs, bullets, tables, bold, italic, links); raw HTML is escaped and unsafe links dropped. Built-in defaults are `backend/policy_defaults/*.md`.
- The public pages stay static HTML for search engines and no-JavaScript visitors (`scripts/build_legal.py` regenerates `legal/*.html` from the defaults) and each page fetches the published version from `GET /api/laundry/policies/{key}` and swaps it in, so edits go live without a rebuild. Extra pages are at `/api/laundry/policies/{key}/page`.
- Sign-ups record the published versions agreed to (for example `T1-P1-R2`). Publishing does not yet ask existing users to agree again.

## GST and Trust & Safety Fee

- GST is added on top of the order (exclusive), default 18%, set in admin under Prices & offers, Taxes & fees. It is worked out on: per-kg price after any coupon, plus the Trust & Safety Fee. Wallet recharges never carry GST. Tips are not taxed.
- The Trust & Safety Fee is a flat amount per order (default 0, max Rs 500), paid at booking, refunded in full if the order is cancelled. It is all TezHelp revenue (ledger `fee_revenue`); the GST on it goes to `gst_payable`. Coupons do not discount it.
- GST is recomputed on the real weight at weighing, so any over or under payment settles through the wallet as before.
- Invoices show the GSTIN and SAC (9997) when set, "Taxable value", "GST @ N%" and the fee line.
- Revenue report: "Sales billed" is before GST; GST collected is shown separately as owed to the government and is not TezHelp revenue. Net = commission + fees - discounts - credits - refunds - claims.
- Not built: credit notes. Admin manual refunds and claims do not reverse GST automatically.
- Policy defaults carry a `rev`. Pages the admin never edited are brought up to the new built-in text automatically; edited pages are left alone, so the admin must add the GST and fee wording to those by hand.

### GST split (marketplace model, as on Urban Company invoices)
- SUPERSEDED BY THE NEXT SECTION for the taxable bases. Two rates: 5% GST on the laundry service (the Pro's supply, charged on the Pro's behalf, SAC 999711) and 18% on TezHelp's own fee, the Trust & Safety Fee (SAC 999799). Both are admin-editable. Taxable bases: service = price after coupon; fee = the fee alone. This replaces the earlier single 18% on everything.
- TezHelp's commission is deducted from the Pro's payout, not billed to the customer, so it is not on the customer invoice (it is a B2B charge to the Pro; the CA should say whether it needs its own invoice).
- Invoice shows the two GST lines separately. A true two-invoice layout (platform invoice plus an invoice on behalf of the Pro) is not built.

### GST bases follow the commission split
- Customer pays price + fee + GST. Example: Rs 1000 price, TezHelp keeps 25% (Rs 250), fee Rs 10: 18% on (250 + 10) = 46.80, 5% on the Pro's 750 = 37.50, total Rs 1094.30.
- A coupon comes out of TezHelp's share first, so the Pro's 5% base never shrinks (the Pro is paid the same). The customer sees only "Est. govt. taxes" (no rates); tapping it shows the explanation. The invoice carries the full breakdown.
- Quote fields: pro_share, gst_service (5%), gst_platform (18%), gst (sum). Built by `gst_parts` in ld_core.

### GST simplified to a flat 18% (for now)
- Default is 18% on both bases (Pro's share and TezHelp's share plus fee), so GST is 18% of price after coupon plus the fee, as in the first version. The split machinery stays; the 5% service rate is just an admin setting (Prices & offers) that can be set back to 5 when the CA confirms the marketplace treatment.


## Manual Pro payouts
- A Pro asks for a payout in the app (minimum Rs 200, up to twice a day, UPI ID must look valid, amount cannot exceed balance minus open requests). Asking moves no money; the request is stored in `ld_payouts`.
- Admin, Money screen, "Pro payouts": requests to pay (name, mobile, UPI ID, amount), balances owed to every Pro, and recent payments. The admin pays by UPI outside the app, then presses **Mark paid** (optional UPI reference). Only then does the ledger post `pro_payable` debit / `gateway` credit, the Pro's balance drop, and the Pro get a notification. A second click is refused.
- **Reject** closes a request with an optional reason shown to the Pro. **Mark paid** on an owed balance (no request) records a payment of any amount up to the balance.
- Nothing is sent automatically. The mock gateway and the "run daily payout" batch were removed. No payout timeline is promised to Pros.

## Special access (Pros who may go beyond their pincode)
- Admin, Pros tab: "Give special access" with a cap of 10, 15, 25 or 50 km. Removing it resets the Pro's choice.
- The Pro (Me tab) then chooses either a distance from her saved home pin (0 to the cap) or "any job in Gurugram". Gurugram means pincodes starting 122.
- Dispatch offers a job to Pros in the order's pincode plus special Pros who reach it; scoring is unchanged, so nearer Pros still rank higher.
- Customers: a pincode counts as served when a normal Pro or a special Pro reaches it. The landing pincode check has no map pin, so it says yes for any Gurugram pincode when a special Pro exists; the exact check runs when the customer pins the address (the usual "not serviceable" message if no Pro reaches that spot).


## Minimum order and team email alerts
- **Minimum order weight is now set for each service and speed** (see Minimum order weight below); `min_grams` is only the global floor.
- **Email alerts** (`backend/ld_mail.py`): a plain-SMTP email goes to `NOTIFY_EMAIL` (default shubh28107@gmail.com) on every new booking and every new Laundry Pro registration. It is sent in the background and never blocks or fails a booking or sign-up. Nothing is sent until `SMTP_HOST`, `SMTP_USER` and `SMTP_PASSWORD` are set in `backend/.env` on the server (a Gmail app password works). Secrets stay on the server.
- Email goes through **Resend over HTTPS** when `RESEND_API_KEY` is set (DigitalOcean blocks the SMTP ports, so Gmail SMTP cannot work from the droplet); plain SMTP remains as a fallback.

## Live admin notifications
- Admin dashboard has a **Notifications** tab first in the menu. `GET /api/laundry/admin/notifications` returns counts of what is waiting (orders with no Pro, Pros to approve, payout requests, open alerts, open claims) and the recent events: new bookings and cancellations (last 48 h), Pro applications and payout requests (while waiting), open alerts (SOS, nobody accepted, claims, late risk, weight, low rating).
- The dashboard asks every **3 seconds** from every tab (`useAdminFeed`), so nothing needs a manual refresh. New items get a red badge on the tab, a pop-up in the top right for 8 seconds, two short beeps (switch Sound off on the tab), and the browser tab title shows the number "(3) New". "Mark as read" clears them. Which items were read is remembered in the browser.
- If the connection drops the tab shows "Connection lost" and keeps trying every 3 seconds.

## Pincode check counts
- Every pincode check on the landing page and the booking screen is saved in `ld_pincode_checks` (pincode, served or not, where it came from, time, and a one-way hash of the visitor's network address and browser; the address itself is never stored). The same visitor checking the same pincode again within 10 minutes counts once. A visitor is a device, so "people" is close to, not exactly, the number of real people.
- Admin > Areas shows people and checks for today, the last 7 and 30 days, a 14 day chart, and checks per pincode (busiest first). Pincodes people check where we have no Pro show up there too, which is where to recruit next. The same events still go to Google Analytics and Meta as `find_location`.

- **Revenue screens show where the customer's money goes.** Customers paid = sales + Trust & Safety Fee − coupons + GST. That splits three ways and the three add up to what was paid: GST (the government's), Pros (their declared share) and TezHelp (commission + Trust & Safety Fee − coupons). TezHelp net revenue then also subtracts late credits, refunds and claims. GST still to pay is the balance of the `gst_payable` ledger account; paying the government is recorded in the admin Revenue screen (`POST /admin/gst-payments`, posts gst_payable down and gateway cash out, never more than is due), which keeps the books balanced and the GST collected figure unchanged.

- **Advance booking: up to 15 days ahead.** Both speeds offer pickup slots for today plus 15 days (`advance_days` in the config; the 8 pm next-morning and 11 am express cut-offs only apply to the nearest day). The booking screen shows a scrolling date strip, then that day's slots. An order whose pickup is more than 24 hours away (`dispatch_lead_hours`) is held: no offers go to Pros and no "not accepted" alert fires until it is within 24 hours, when the normal dispatch rounds start by themselves. The admin Overview "Waiting for a Pro" counts only orders in that window; the rest show as `scheduled`. Payment, cancellation and refunds work as for any other order.

- **Coupons: edit, conditions, and customer-side apply.** Admin can edit any coupon (the code stays fixed; the form replaces the whole coupon, so a cleared limit is really cleared; new orders only). Conditions: minimum order (checked on the laundry price before the coupon, taxes and fees), services it works for, first order only, dates, use and budget limits. On the booking screen a coupon is only applied after the customer taps Apply (or taps an offer); a bad code shows its reason under the box and the price stays as it was. "Offers for you" lists the public coupons for the order being built: usable ones first with the saving, the others greyed with the reason (for example "needs an order of at least Rs 900"). Private, paused, used-up codes and first-order codes for returning customers are not shown.

- **One way to show an order's money, everywhere (Overview, Revenue, Orders, order detail).** Order value (price of the laundry + Trust & Safety Fee) − discount = **sale amount**. The sale amount splits into the **Pro share** (exactly the declared %) and the **TezHelp share** (the rest, which includes the Trust & Safety Fee and bears the discount). **GST** is added on top and is not TezHelp's money. **Customer pays = sale amount + GST.** For a delivered order this uses the final bill, before weighing the booking estimate (`ld_reports.order_money`). Net revenue then subtracts credits, refunds and claims from the TezHelp share. Revenue also shows the customer wallet total and how many customers hold it, beside what is owed to Pros and the GST still to pay ("money held for others"). The Overview is built as: attention strip, how the business is doing, where the money goes, money held and spent, service health. Orders has a booking summary (booked today, waiting for a Pro, in progress, delivered) and counts on every stage.

- **Pickup slots: tomorrow morning until 11:55 pm, and admin on/off.** A next-day customer can book any of tomorrow's slots, morning included, until 11:55 pm today (`cutoff.next_day`, was 8 pm). Express is unchanged (same day, until 11 am). The admin can switch any pickup slot on or off in Prices & offers > Pickup slots (`slots_off`, per speed, by start time, applies to every day). An off slot is still returned to customers with `available: false` and shown greyed out as "Not available"; booking it is refused by the server.

## Settings: pickup slots, cancellation, reschedule, refunds
- Admin has one **Settings** section (tabs: Pickup slots, Cancellation, Reschedule, Refunds & claims). Prices & offers keeps prices and coupons only. Every save goes through `PUT /admin/config` and is audit-logged.
- Cancellation: `cancel {until: booked|assigned, free_hours, fee}`. Default is free until pickup starts (unchanged behaviour). A fee applies only when the customer cancels closer than `free_hours` to pickup; it is taken from the wallet refund and never exceeds what was paid. Admin cancels never charge a fee.
- The fee is booked to the new ledger account `cancel_fee_revenue`. No GST is charged on it; confirm with the CA before using a fee. It counts in Revenue as TezHelp income.
- Reschedule: `reschedule {enabled, max_times, min_hours}`. The customer picks from open slots only. If a Pro had accepted, the job is released, the Pro is told and the order is offered again for the new time. Price and payment stay as they were.
- Refunds always go to the wallet. The problem window, claim cap per order, item claim multiple, late credit and referral credit are editable in Settings.
- Update the refund policy text under Policies and the FAQ line "free until pickup" if a fee or a shorter free window is set.

## Minimum order weight (no pickup charge)
- Pickup and delivery are free on every order. There is no pickup & drop charge (a Rs 100 charge was built, then dropped by the owner the same day).
- `min_order_grams {service: {speed: grams}}` in config, default 5000 for all four options, editable in Settings > Pickup slots. The quote refuses a weight below it ("The minimum order for ... is N kg"), the booking stepper starts at it, and `/laundry/prices` returns it. A load that weighs less when the Pro weighs it is billed at the minimum (the final quote skips the check). `min_grams` (1000) stays as a global floor.
- Website FAQ, welcome page, intro, account help and the default Terms (section 4) and Refund Policy (re-weigh row) say so. `DEFAULT_REV` is 9, so policy pages the admin never edited update themselves; edited pages must be changed by hand under Policies. The copy says "5 kg to start with"; if the admin changes a minimum, the app shows the live value but the static website and policy text still say 5 kg.
- The minimum weight in text is live, not typed in. Policies: write `{{min_weight}}` in a policy and the server fills it in from Settings when the page or preview is shown ("5 kg", or each service and speed when they differ); the built-in Terms use it (`DEFAULT_REV` 10). Website: the welcome page caption, the landing FAQ (`{min}`) and the account help read `/laundry/prices` (`minWeightText` in `kit.tsx`). Policy pages the admin edited by hand keep their own words until `{{min_weight}}` is typed into them.

## Ambassador program
- Config `ambassador {enabled (default off), valid_days (90), free_grams {wash_fold: 20000, wash_iron: 10000}, rate {wash_fold: 5200, wash_iron: 5200}}`, edited in Settings > Ambassadors. Ambassadors live in `ld_ambassadors` (customer, active, starts_at, expires_at); admin adds one by mobile number with a validity (default `valid_days`), can extend (from today if already expired), pause and resume. All audit-logged.
- Next-day orders only. Free kilos are per service, counted per calendar month in IST, used first on each order; the rest is billed at the ambassador rate (never above the regular rate). Express is regular price. A coupon code cannot be combined (the quote refuses it and the booking screen hides the coupon box).
- Money: the free kilos and the price cut are one `discount` on the quote, so they are booked like a coupon: TezHelp's cost (`marketing`), the Pro is still paid on the full regular price, GST is on what the customer pays, and they show in Discount spend under "Ambassador program". A fully free order has payable 0 and skips the wallet.
- Usage is read from the orders themselves (`quote.ambassador` / `final.ambassador`, cancelled orders excluded), so a cancelled order gives its kilos back. The final bill re-works the free kilos on the real weight, from what the month had left when the order was placed, even if the program has since expired or been switched off.
- The customer sees a card under Account (kilos left, rate, reset date, valid until) and a split line on the booking screen. Terms section 6 has the clause, with `{{ambassador_benefit}}` filled from Settings (`DEFAULT_REV` 11).
- Open: the ambassador rate (Rs 52) is below the Wash + Fold next-day price (Rs 69). It is the ambassador price for every kilo past the free allowance, not the regular price.

## Weighing at the doorstep
- The Pro weighs the clothes when collecting them at the customer's door and takes a photo of the scale. The `collect` step now needs `grams` and a photo; that weight is billed (rounded up to the half kilo, minimum order weight applies), the final bill and the Pro's earning are worked out right there, and any refund or extra due is settled at that moment (`settle_weighing`). The extra must be paid before the Pro can start delivery, as before.
- Steps are now collect (weigh), sort, wash, dry, fold, out, deliver. Fold moves the order to `ready` when it has a weight. The old `weigh` step stays only for orders collected before this change (no `final_grams`): they are weighed once after folding, then continue as before. It refuses an order that was already weighed.
- Prices are "per kg of weight at pickup", not dry weight. Updated: FAQ, welcome, account help, intro cards, Pro pages, the default Terms (section 4) and Refund Policy, and `core.py` text. `DEFAULT_REV` 12.

## Pilot: orders over WhatsApp, paid by UPI QR
- A pilot order is a normal order with `source: "pilot"`. It is created from the public `/order` form (no login) or by the admin (Pilot > Add order) from a WhatsApp chat. Pricing, minimum weight, slots and billing are the same as in the app; no coupon or ambassador benefit applies.
- The customer is a guest record (`status: "guest"`, mobile `pilot:<10 digits>`), reused by mobile number. It cannot log in, does not show in Customers and does not block a later registration with the same number.
- Pilot orders are never offered to Pros. The admin assigns a Pro from Orders (Pilot > Assign a Pro opens it). The Pro runs the job as usual; weighing at the door re-bills the order and the extra becomes due.
- Payment happens outside the app. The admin records it in Pilot (Mark paid, Record refund, Undo last). Each entry is posted to the ledger (`pilot_payment` / `pilot_refund`: gateway against `order_paid:<id>`) and counts as money received in Revenue. The Pro cannot start delivery while an amount is due.
- Overpayment or a cancelled order leaves the money on the order ("Refund due") until the admin records the refund. Nothing is sent back automatically.
- The customer tracking page `/t/<token>` shows progress, the delivery code, what is due and a UPI QR (`upi://pay` built from the UPI ID in Pilot setup). It only shows a QR once a UPI ID is saved.
- The website welcome page shows Order on WhatsApp when a WhatsApp number is saved; it opens wa.me with the editable ready-made message (`{order_link}` is replaced with the order form link).
- Public endpoints are rate limited (8 orders per hour per IP). Orders in a pincode with no Pro are refused on the public form; the admin can override.

## Ordering mode (Settings > Ordering)
`pilot.mode` is `login` (default) or `pilot`. In pilot mode the website's Start your order buttons open `/order`, the hero Log in button is hidden and Order on WhatsApp shows. The nav Log in link stays for Pros and admins. Switching back restores the login flow; no data changes.

## Pilot order tracking (Meta Pixel and GA4)
The public `/order` form sends `begin_checkout` (once, on the first thing typed) and, when the order is placed, `purchase` with `transaction_id` = order id, `value` = the payable amount in rupees after any coupon, and `new_customer`. New customers also fire a Meta custom event `FirstPurchase` (event id `first-<order id>`). Admin-created orders never fire events. "Order on WhatsApp" fires `whatsapp_click` (Meta: Contact). utm tags and fbclid are saved in the browser for 30 days and stored on the order (`attribution`), shown in the new-order email. Not built: Conversions API from the server.

## Partner referral codes (Pilot)
- Table `ld_partners` (admin: Pilot > Partners), seeded TH01 to TH30 active with blank names on first use; more can be added, codes never change. Fields: code, name, role, phone, UPI ID, active.
- A partner code typed in the order form's code box gives the same discount as WELCOME (a copy of the WELCOME coupon with its limits removed and a minimum of Rs 100 of laundry), up to 3 orders per customer. WELCOME and all partner codes share one allowance of 3 discounted orders; they cannot be combined on an order. A cancelled order releases its use. A partner cannot use their own code (phone number match). All of it is checked on the server.
- The first partner code a mobile number orders with is saved on the customer as `referred_by {code, at}` and never replaced. Each order stores `partner_code` (the code typed) and `referred_by` (the customer's partner). The admin Pilot list shows both, filters by code, and exports CSV; the new-order email names the code.
- Admin-created (WhatsApp) orders use the same code box ("Referred by / coupon code"), same rules and attribution. No purchase event is sent for them.
- `/order?code=TH07` fills and applies the code. The Purchase event carries `coupon`.
- Payout report (Pilot > Partner payouts, any dates, CSV): per code, new customers, completed first orders (Rs 50) and repeat orders within 90 days of the customer's first order (Rs 10). A first order is the customer's earliest order that was not cancelled. Only delivered orders with the payment received count, dated by delivery. Mark as paid records the amount, date and the orders covered; those orders can never be paid again, even in an overlapping range. The rates are constants in `ld_pilot.py`.

## Iron only service
Service `iron_only` ("Iron only"): Rs 49/kg next-day, Rs 89/kg express, 5 kg minimum on both, same Trust & Safety Fee and GST rules. TezHelp's share is set to 40% next-day and 50% express, copied from Wash + Iron; change it in Admin > Prices. Pros need the ironing unlock, as for Wash + Iron. Not part of the ambassador program. The Pro job steps are the same as other services (including wash and dry).

## Overview and Revenue: money received, orders by stage, App vs Pilot
- Sales are still counted when an order is delivered (that is when the ledger posts revenue). Pilot payments marked as received were in the ledger as cash but no screen showed them, so a paid pilot order looked like ₹0 until delivery.
- Both screens now share three blocks: **Money received** (cash by the day it arrives: app payments and wallet top-ups, pilot QR payments, refunds paid back), **Orders by stage** (booked, delivered, in progress, cancelled) and **Sales and where the money goes** (order value to net revenue). Each figure is shown for Total, App and Pilot.
- `ld_reports.revenue_totals(start, end, only=None)` takes `only="app"|"pilot"`; a ledger row belongs to pilot when its `ref` is a pilot order id. GST paid and Pro payouts belong to neither, so they appear in the total only.
- `/admin/revenue` now also returns `by_source`, `pipeline` and `pilot` (to collect, received on orders in progress, to give back, order list). Guests are no longer counted as sign-ups in analytics.

## Ironing by the piece, and Tez (28 Dec 2026)
Replaces "Iron only service" above for new orders. Owner's prices: Rs 12 a piece next-day, Rs 15 express, Rs 30 Tez (back within 120 minutes).
- New service `iron_piece`. The old `iron_only` (by the kilo) is retired: it cannot be booked, but orders already made with it are still billed by the kilo. A new key means prices saved in the live settings for the old service cannot leak into the new one.
- An order is still stored in grams everywhere. For ironing, grams = pieces x 250 (`PIECE_GRAMS`), so Pro capacity and the kilo reports stay about right. Prices use `price_of()`, text uses `qty_text()` / `qtyText()`.
- Third speed `tez`, only for `iron_piece` (`speeds_of()`). Hourly pickups 10:00 to 18:00, today and tomorrow, 30 minutes of notice. The 120 minutes start when the Pro marks the clothes collected (`do_step` resets `deliver_by`). Late Tez goes back to the next-day price, the same rule as Express. A Pro needs the express unlock for it.
- Minimums 15 pieces (next-day, express) and 5 (Tez), editable in Admin > Settings. Most in one order: 60, and 15 for Tez (`max_pieces`). TezHelp's share is 25%, as for the other services now.
- The Pro counts at the door with a photo instead of weighing, and the wash and dry steps are skipped.

## Services picked, weighed at the door (1 Jan 2027)
- The customer picks one or more services and never a weight. The booking page and the pilot order form say that the Pro weighs at the door and the real weight is billed, and show each service's minimum load.
- App bookings take only a booking amount now (`booking_deposit`, Rs 49, in config). It counts towards the final bill. After the Pro weighs, the rest is due before delivery, as before. A load under the minimum is billed at the minimum. Pilot orders are still paid outside the app.
- An order can hold several services. `quote.lines` / `final.lines` carry one row per service (own rate, Pro share). The washing services share one minimum. One Trust & Safety Fee, coupon applied to the lines it covers, GST on the total. `order["service"]` is the first line (wash before iron), so older code that reads one service still works. Tez is ironing only, one service.
- The Pro's collect step takes `lines` (service + weight each) with one photo, from the camera or the gallery. The washing weights add up to the scale total. The Pro can add or drop a service at pickup; adding ironing needs the iron unlock.
- Ambassador free kilos apply only to single-service orders.
- Older apps that still send `service` + `est_grams` are priced and charged exactly as before.

- A Pro can go back to step 1 after a mistake, until washing starts. It clears the weighing and photos and settles the payment again on the new weight.

## Review request after delivery
- Admin order sheet (delivered or closed orders) has a button that opens WhatsApp with a message asking the customer to rate TezHelp on Google and follow on social media. It is sent from the admin's own WhatsApp (wa.me link), and the order records when it was opened. Links are set in Settings, Reviews & social (`reviews` in config).

## App opens on login; booking in 2 steps (phone app only)
- The Android/iPhone app no longer shows the welcome page: a signed-out visitor lands on Log in, with a top bar (logo, Create account) and a bottom bar (Book, Log in, Help). The website keeps `/welcome`. Logic: `IN_APP` in `src/laundry/guest-shell.tsx`.
- Booking uses the pilot form split into two steps: 1) services and pickup time, 2) address, coupon and confirm. No wallet and no Rs 49 payment; the team assigns a Pro and records the payment.
- A signed-in customer's booking is created on their own account (`create_order(..., account=user)`, channel `app`), so it shows under Orders. A signed-out visitor books via `/order` as before (guest record, tracking link).
- Needs a new app build; the website picks it up on deploy.

## App links, payment after weighing, Pro start/reached
- Settings → Reviews & social has "Customer app links" (Google Play, App Store). The website Book tab, the /order done card and the tracking page show them; an empty link shows "Coming soon". In the app the customer logs in or creates an account so orders are tracked there.
- The website's logged-in Book tab uses the same 2-step form as the app (the old wallet-based form is removed).
- The UPI link and QR reach the customer only after the Pro has collected the clothes and recorded the real weights or pieces (`final` is set), on the tracking page (`pay_state`) and in the app order (`pay`). Before that the page says when it will appear. The wallet "Pay now" banner is hidden for pilot orders.
- Pro job screen: "Start pickup" and "I have reached" (steps `start`, `reached`, status stays `assigned`); each notifies the customer and shows on the tracking page and in the app (`pro_stage`). Reached also marks start if it was missed.
- Needs a new app build for the Pro and customer app changes.

## Account deletion page
- Public page `/delete-account` (https://app.tezhelp.com/delete-account) for Google Play's account deletion link: how to ask (email support@tezhelp.com or WhatsApp), what is deleted, what is kept. Deletion is done by the team within 7 days after confirming with the customer. It is a website page, so no app build is needed.
