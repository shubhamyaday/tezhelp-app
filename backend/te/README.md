# Tez: TezHelp's AI home agent (v0.1)

"Your home has Tez now." Tez takes a household need in natural language, looks up what TezHelp knows about the home, raises
real requests for the TezHelp team, tracks them, and sets care reminders. It never books, pays, or promises anything the
backend hasn't confirmed.

## What it is (and isn't) in v0.1
- **Is:** a Claude-powered agent with 9 controlled tools, a persisted request lifecycle, a human-operations handoff (admin
  screen + push), reminders that are actually delivered, a chat screen, and an Agora voice boundary.
- **Isn't:** a booking or payment agent. Services the app already sells (Bathroom Care) are booked and paid for by the
  customer in the existing booking flow; Tez gives the real price, real open slots and a Book button. Everything else becomes a
  request that people on the TezHelp team work by hand.

## How it plugs into TezHelp (reused, not rebuilt)
| Need | Reused from TezHelp |
|---|---|
| Login / identity | `core.current_user` (session JWT); admins = `role == "admin"` |
| Homes | `households` collection (owned by `user_id`) |
| Services, prices, slots | `services` collection + `core.availability()` |
| Service history | `bookings` (completed / upcoming) |
| Membership | `core.active_membership` / `membership_view` |
| Notifications + push | `core.notify` (in-app + existing push relay) |
| Audit | `audit_logs` (all Tez entries have action `te.*`) |
| Rate limiting | `core.rate_limit` |
| Reminder delivery | existing reminder loop in `server.py` |

Tez is one Python package (`backend/te/`), mounted with one line (`include_te(app)`) in `server.py`. No new services,
frameworks or infrastructure.

## Files
```
backend/te/
  routes.py        HTTP endpoints (customer, operations, Agora callback) + error mapping
  runtime.py       settings from env, object wiring, index creation
  agent/           orchestrator (Claude tool loop + grounding guard), system prompt, LLM adapter, conversation store
  tools/           9 tool schemas + registry (identity injection, validation, audit)
  requests.py      request service: creation, lifecycle, proposals, approval, escalation
  lifecycle.py     19 statuses, allowed transitions, who may trigger which
  homes.py         home context from households/bookings/requests/reminders/membership
  catalogue.py     service catalogue from the services collection (+ admin-declared hand-sourced categories)
  reminders.py     care reminders + delivery
  ops.py           operations gateway (queue / signed webhook) + notifier
  audit.py         audit logging into audit_logs, with secret scrubbing
  voice/           Agora client + voice session manager + streaming LLM bridge
backend/tests/test_te.py, te_support.py        40 tests (no network, no API key)
frontend/app/te.tsx, te-requests.tsx           chat screen, "My requests"
frontend/src/components/TeRequestCard.tsx      request card with approve / cancel / report-issue
frontend/src/admin/te.tsx                      admin "Tez requests" section
frontend/src/te/types.ts                       API types
changed: backend/server.py (+8 lines), backend/requirements.txt (+3), frontend/app/(tabs)/home.tsx (+13),
         frontend/app/admin/index.tsx (+4)
```

## Database (new collections, all prefixed `te_`; no existing collection is modified)
`te_requests`, `te_reminders`, `te_conversations`, `te_ops_queue`, `te_voice_sessions`. Indexes are created at startup
(including unique idempotency keys). Tez writes into the existing `audit_logs`, `notifications` (via `core.notify`) and reads
`settings` for two optional keys: `te_members_only` (bool) and `te_ops_sourced` (list of `{name, category, keywords}` for
categories the team will source by hand).

## API
Customer (TezHelp session): `GET /api/te/config`, `POST /api/te/chat`, `GET /api/te/chat/latest`, `GET /api/te/conversations`,
`GET /api/te/conversations/{id}/transcript`, `GET /api/te/requests`, `GET /api/te/requests/{id}`,
`POST /api/te/requests/{id}/approve | cancel | report-issue`, voice: `POST /api/te/voice/sessions`,
`GET /api/te/voice/sessions/{id}`, `POST /api/te/voice/sessions/{id}/end`.
Agora callback: `POST /api/te/voice/llm/chat/completions?sid=...` (per-session secret, not a user token).
Operations (TezHelp admin): `GET /api/admin/te/queue`, `GET /api/admin/te/requests/{id}`,
`POST .../transition | proposal | publish-proposal | assign | notes`, `GET /api/admin/te/audit/{customer_id}`,
`GET|PUT /api/admin/te/settings`, `POST /api/admin/te/reminders/deliver`.

## Tools (the only things the agent can do)
`get_home_context`, `create_request`, `update_request_details`, `get_request_status`, `get_request_history`,
`get_service_catalogue`, `add_request_note`, `escalate_to_operations`, `create_care_reminder`.
There is deliberately **no tool to approve, pay, book or change a request's status.** Approval is a customer-only API call
against a proposal the team published, with the exact amount re-confirmed.

## Request lifecycle
`submitted → under_review → … → closed` (19 statuses; see `lifecycle.py`). The backend validates every change and who may make
it: Tez can only create/edit/annotate/escalate; the team moves requests along; only the customer can approve or cancel.
A proposal can only be created while a request is under review or being sourced, and only becomes approvable after the team
publishes it. Approval is **not** payment; `payment_pending`/`confirmed` are set by the team, and no payment is taken through Tez.

## Agent configuration
Claude via the Anthropic Messages API: model `TE_MODEL` (default `claude-sonnet-5-5`), tool use, max 8 tool iterations per turn,
1,024 max output tokens, prompt-cached tool definitions. System prompt: `agent/prompt.py`. A **grounding guard** checks each
reply: request IDs and rupee amounts must come from a tool result or the customer's own message; otherwise one correction retry,
then a safe fallback message.

## Environment variables (backend/.env)
| Variable | Required | Notes |
|---|---|---|
| `ANTHROPIC_API_KEY` | **yes** | Without it Tez returns "Tez isn't available right now" (HTTP 503); the rest of the app is unaffected |
| `TE_MODEL`, `TE_MAX_TOKENS`, `TE_MAX_TOOL_ITERATIONS` | no | defaults above |
| `TE_OPS_GATEWAY` | no | `queue` (default) or `webhook`; webhook needs `TE_OPS_WEBHOOK_URL`, `TE_OPS_WEBHOOK_SECRET` |
| `TE_VOICE_ENABLED`, `TE_PUBLIC_BASE_URL`, `TE_VOICE_LLM_SECRET`, `AGORA_APP_ID`, `AGORA_APP_CERTIFICATE`, `AGORA_CUSTOMER_ID`, `AGORA_CUSTOMER_SECRET`, `AGORA_ASR_JSON`, `AGORA_TTS_JSON` | voice only | see below |

## Security
- Identity comes only from the verified TezHelp session and is injected server-side. Tool schemas have no customer field and
  reject unknown arguments; request bodies reject unknown fields.
- Every query is scoped to the customer; another customer's request or home is indistinguishable from a missing one.
- Home access validated; accounts with several homes must choose one.
- Pydantic validation on every tool input; backend business rules and lifecycle checks on every action.
- Idempotency: request creation, escalation, reminders, and chat retries (client `message_id`).
- Every tool call, including rejected and failed ones, is audited (`audit_logs`, `te.*`), with secrets scrubbed.
- Internal errors never reach the model or customer. Rate limit: 40 chat messages / 10 min / user.
- Customer notes can't be internal; internal ops notes never reach customers.
- Agora credentials stay on the server; Agora authenticates to our LLM bridge with a per-session secret.

## Agora voice: status
**Built, covered by mock-level tests only; not run against a live Agora project.** Session start/stop, RTC token minting, the
streaming custom-LLM bridge (same orchestrator, tools, guard and audit; role never elevated). Endpoint, auth and body shape were
checked against Agora's public docs, which did not cover `llm.api_key`, `input_modalities` or `vendor: "custom"`; confirm those
in your project. To go live: Agora project with Conversational AI enabled; ASR and TTS vendor config (TTS needs its own key);
a public HTTPS `TE_PUBLIC_BASE_URL`; `pip install agora-token-builder`; and a client using the Agora RTC SDK to join the channel
returned by `POST /api/te/voice/sessions`. There is no voice UI in the app yet.

## Testing
- **40 backend tests pass** (`cd backend && pytest tests/test_te.py -p no:xdist -o addopts=""`; in-memory Mongo, scripted
  model, no network): your 7 scenarios (including failure paths), approval flow and exact-amount check, isolation between
  customers, lifecycle rules, idempotency, audit, the grounding guard, LLM outage, reminder delivery, and HTTP auth/gating.
  Removing the guard, the customer scoping, or the amount check each makes tests fail.
- **Frontend:** the web build compiles; the new screens and files type-check and lint clean. The 3 `tsc` errors in
  `src/theme.ts` exist on the untouched repo too.
- **Browser run** against the real backend (in-memory DB): empty state, creating a request, a Book link for a bookable service,
  thread restored after reload, request list, admin queue and detail all rendered with no console errors.
- **Not tested:** the real Claude model (the tests and the browser run used scripted/rule-based stand-ins, so they show the
  guarantees enforced in code, not how Claude phrases things); a real MongoDB; the native iOS/Android apps; Agora; push delivery.

## Known limitations
- No appliance/kitchen/room data exists in TezHelp, so Tez reports those as "not on file" and asks the customer.
- Tez cannot create bookings or take payments. Payment for a Tez proposal is arranged by the team outside the app.
- Tez replies in plain text (no markdown); no attachments or image upload yet; no streaming of replies in the text UI.
- Admin screen has no unread count or push-to-admin deep link yet; ops sees new requests when they open the Tez section (admins
  also get a notification).
- The old Tez concierge is untouched; two assistants will coexist until you decide what to do with Tez.
- The grounding guard covers request IDs and rupee amounts, not every possible claim; keep a human in the loop at first.

## Recommended next milestone
Run a supervised pilot with the real model: set `ANTHROPIC_API_KEY`, turn on `te_members_only`, run the 7 scenarios by hand,
and read the `te.*` audit trail and transcripts daily. Then: add appliance records to households, wire a payment step for
approved proposals, and only then build the voice UI.

## Market options (web discovery)
Tez can search the open web for providers near the customer's home (`find_market_options`) and hand a chosen one to the TezHelp team (`shortlist_market_option`).
- Uses Anthropic's server-side `web_search` tool in a separate, tool-less call (`te/market.py`), localised to the home's city. Only locality + city are sent.
- Every option needs a real https citation; a price is kept only if a cited snippet contains the number. Computed ranges are code-made. Options are labelled "found online, not verified", `is_quote: false`.
- Shortlisting adds a note, escalates (`provider_verification`) and books/charges nothing; a human verifies, then the normal proposal -> customer approval flow applies.
- Limits: 10 live searches/customer/day, 24h cache per service+area. Admin switch `te_market_enabled`. Env: `TE_MARKET_ENABLED`, `TE_MARKET_MODEL`, `TE_MARKET_MAX_SEARCHES`, `TE_MARKET_DAILY_LIMIT`.
- Needs web search enabled for the Anthropic org. Not yet run against the live API.
