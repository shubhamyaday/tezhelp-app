# Home Management Engine (phase 1)

Mounted with `include_home(app)` (`/api/home/*`, `/api/admin/home/*`). Reuses the existing plans, Razorpay verification + webhook, households, memberships and notifications.

- **Plans**: Premium and Gold are ordinary plans with a `home` block (`tier`, `setup_method`, `inspection`). Created as unpublished, price-0 drafts at startup; the admin sets price/benefits/visits and publishes. Nothing is hardcoded.
- **Activation hook** (`on_membership_activated`, called from `activate_membership` after verified payment): links the membership to one household (reuses the customer's existing one, never duplicates), builds the home profile and bathroom entities, and grants Gold's one-time inspection. Renewals/re-purchases never grant another; admin can authorize extras. A failure here is logged and never undoes the payment.
- **Profile**: rooms (12x12 floor grid, floors), bathrooms, kitchen, assets with next-maintenance dates, completion score (admin-weighted), setup steps, readiness checklist, lifecycle label (membership state is separate from readiness).
- **Inspection**: slots with capacity, reschedule cutoff and limit, admin assignment, inspector (partner role) works only on their assigned open inspection, completion blocked until required sections and profile data are in, entitlement consumed once.
- **Care plan**: suggestions only. Paid items need customer confirmation, which creates a task and never a booking or charge.
- **Recurring visits**: proposed slot or a scheduling task when nothing is free; never a blind booking.
- **Reminders**: in-app/push via `notify`, deduped, capped per user per day, admin-configurable.
- Settings: `home_engine` in the global settings document (`GET/PUT /api/admin/home/settings`).

Not built yet: real 3D view (an interactive floor plan is used), photo upload, field-pro app screens (API exists), vendor entities, WhatsApp/SMS channels, OTP/email steps inside the new checkout (existing login is used).
