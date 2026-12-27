# Implementation plan

## Implementation status

Application work through the local pilot is implemented against SQLite and the verified Dellivery TMS sandbox API. The local `.env` selects live TMS mode; customer channel delivery stays disabled because no provider credentials/account are configured. Docker runtime and browser build acceptance remain open.

| Phase | Local implementation | Live or runtime status |
|---|---|---|
| 0. Contract and artifact review | Source pack reviewed; sandbox contract probed with the tenant key | Synthetic sandbox read/write checks completed |
| 1. Foundation | API, SQLite schema, auth, encryption, worker, static console serving | Local static/API smoke check passes; Docker daemon unavailable |
| 2. TMS and ingestion | Verified live adapter, per-key limiter/client, operation ledger, persisted poll cursor, mock adapter | Synthetic write/readback checks pass; live customer ingest is not running unattended |
| 3. Conversations and safety | Deterministic policy, local extraction, masking, templates, STOP, takeover | Live TMS actions enabled; customer channel disabled; masking recall not established over the full corpus |
| 4. Console and evaluation | Operations API/UI, evaluation hooks, fixed-clock replay and structured scorer | 300-case replay ran: 67.7% action accuracy; 0 safety and duplicate-write failures; address field accuracy remains low |
| 5. Verification and pilot readiness | Tests, Docker single-service packaging, Render Blueprint, runbook and gap documentation | Public Render root/assets/health pass; hosted ops login and incognito-browser checks remain |

## Phase 0: contract and artifact review (source review and sandbox contract verified)

- Source pack inspected: client brief, kickoff transcript, README, 2,000 NDR records, and all 300 gold cases.
- Verify sandbox auth, NDR pagination and lookup, shipment reads, serviceability, write payloads, and write readback using synthetic records.
- Review `discovery.md`, `architecture.md`, and this plan; resolve assumptions and sign off on metrics and policy.
- **Gate:** use synthetic sandbox NDRs for contract testing; do not test writes on customer-owned shipments.

## Phase 1: foundation

- Scaffold FastAPI, React/TypeScript, SQLAlchemy models, Alembic migrations, typed config, Docker Compose, health checks, structured redacted logging, and auth/tenant boundary.
- Add SQLite schema constraints, timeline append-only controls, durable jobs, and repository/service interfaces.
- Verify schema migration and local compose startup.

### Progress

- API/configuration shell, SQLite model metadata, initial migration, worker loop, authenticated operations API, encrypted message storage, and operations console are present.
- Persistent tables cover NDRs, conversations/messages/state, outcomes, encrypted TMS credentials, TMS operations, append-only timeline, opt-outs, assignments, scheduled jobs, and evaluation runs/cases.
- Tenant-scoped bearer tokens and role checks protect operations APIs. Customer messages, structured state/outcomes, evaluation cases, and TMS keys use AES-GCM ciphertext; opt-out identity uses a tenant-scoped HMAC.
- 40 tests pass; one PostgreSQL integration test is skipped without `TEST_DATABASE_URL`. Python compilation and `docker compose config --quiet` pass.
- Compose uses one FastAPI/SQLite service and a persistent named volume. Vite production build passes; Docker runtime remains unverified because Docker is unavailable.

## Phase 2: TMS adapter and ingestion

- Implement only verified endpoint contracts; tenant/key configuration, pagination, 30/minute/key limiter, timeout and transient retry policy, `Retry-After`, and sanitized errors.
- Implement persistent operation ledger and reconciliation for uncertain writes; use contract-supported idempotency only.
- Poll NDR feed, deduplicate, persist, and create eligible outreach jobs. Add adapter mocks.

### Progress

- Live HTTP adapter maps the verified endpoint paths and response shapes. Safe reads retry on transient failures; writes retry only with a non-empty idempotency key and reuse the same key. `Retry-After`, exponential backoff, and jitter are supported.
- A per-key rolling-window limiter is implemented at 30 requests per 60 seconds; key identity is hashed and kept out of logs. Conversation work takes priority over polling.
- The operation ledger has locked state transitions, leased claims, expired-claim-to-uncertain handling, a per-NDR logical re-attempt constraint, and canonical idempotency keys.
- Tests cover retry timing, repeated idempotent write after timeout, no retry for a non-idempotent write timeout, hashed limiter key, and uncertain-operation transition rules.
- Authenticated sandbox probes verified NDR pagination and lookup, shipment/pincode shapes, and synthetic re-attempt/address/prepaid/RTO/opt-out writes with shipment readback.
- Live and mock adapters share the exact TMS method names. Each API key has a separate client/limiter; credentials are encrypted at rest, and polling resumes from a persistent per-tenant cursor.
- One-reminder scheduling and outbox state use SQLite rows. Customer channel dispatch is disabled until a provider/account is configured.

## Phase 3: deterministic conversations and safety

- Implement reason-specific state machine, confirmation rules, language/script handling, validation, STOP, refusal, one-reminder scheduling, and takeover locks.
- Add interchangeable structured LLM provider for language/intent/field extraction and response drafting; mask PII and validate every output.
- Add authorized TMS actions and verify-before-confirm behavior.

### Progress

- Typed reason, intent, slot, phase, and action schemas reject unknown fields/actions. The policy engine proposes actions and cannot call tools.
- Re-attempts enforce offsets 0–3 and Sunday exclusion; address updates require a valid six-digit pincode and a serviceability result. Action requests require a second-step confirmation.
- STOP and confirmation are checked locally; STOP persists suppression and cancels queued reminders/outbound messages. Sender ownership is checked under conversation locks.
- Added a strict extraction schema, local rule provider for mock mode, Hindi/Hinglish/Tamil/English templates, and PII masking/local address extraction. No third-party model is enabled; corpus-wide PII recall is not proven.
- Conversation state, message bodies, and outcome details are encrypted at rest. Live TMS actions require shipment readback verification before the workflow reports success.
- Live sandbox writes were exercised on synthetic records and verified with shipment reads. Live customer messaging and complete PII recall validation remain pending.

## Phase 4: operations console and evaluation

- Build inbox filters, conversation/timeline/outcome panels, assignment, takeover, manual messaging, pause/resume, and metric views.
- Implement evaluation-only endpoints exactly as specified and hide them when the flag is false.
- Implement reproducible 300-case runner, gold comparison, machine-readable report, and human summary.

### Progress

- Operations APIs and UI cover filtered inbox, conversation detail, encrypted messages, outcome, timeline, assignment, takeover/release, AI pause/resume, manual queueing, and persisted metrics.
- Evaluation endpoints are included only when `EVAL_HOOKS=1` or `EVALUATION_MODE=true`; they match the requested request/response shape. Supplied TMS keys are encrypted at rest and not logged.
- Added structured scoring for action, address, pincode, slot/day, language, confirmation, STOP, reminders, TMS action, and duplicate writes. Natural-language response text is not compared.
- The fixed-clock `python -m eval.run` replay produced predictions for all 300 records. Action accuracy is 67.7%; address line and landmark accuracy are 23.6%, pincode accuracy 36.4%, and slot/day accuracy 75.3%. Safety failures and duplicate-write failures are both zero. Mismatches are retained in ignored local reports.

## Phase 5: verification and pilot readiness

- Add unit/integration coverage for all 20 required scenarios and every provided gold case; use synthetic PII and mocked external systems.
- Verify operational metrics definitions, concurrency/idempotency, restart-safe reminders, opt-out race handling, and Docker Compose demo flow.
- Document API, deployment, demo, known TMS gaps, and incident/reconciliation procedures.
- Create/publish a public GitHub repository only when repository credentials and publishing authorization are available; deployment requires an agreed target and secrets.

### Progress

- Tests cover policy, multilingual local extraction, STOP/confirmation, serviceability, mock pagination/idempotency, transient HTTP errors and total budget, PII masking, auth, evaluation, pagination resume, and opt-out suppression. Current suite result is 40 passed, 1 skipped.
- The fixed-clock replay covers all 300 records; exact metrics are printed and saved by `python -m eval.run`. Address-field extraction remains a material accuracy gap.
- `docker compose config --quiet` passes. Vite production build and local static/API smoke check pass. Docker build/runtime remain unverified because the local Docker daemon is unavailable.
- Render URL is live at `https://ndr-rescue-u0mu.onrender.com/`; root, JS/CSS assets, liveness, and readiness return 200. The local ops token returns 401 on the hosted API, so hosted test login is pending. Customer channel remains disabled; no provider account was supplied.

## Acceptance criteria

- No undocumented TMS contract or action is implemented.
- An NDR is ingested once; a logical re-attempt cannot create duplicate bookings under retries or concurrent requests.
- An uncertain non-idempotent write is reconciled or held for human review; it is never blindly repeated.
- Customer outcome messages follow verified TMS state; STOP suppresses all queued/future automated sends.
- AI and human outbound messages are serialized; takeover and assignments are auditable.
- Evaluation output is deterministic for a fixed dataset/provider/config, reports each required metric, and never uses exact natural-language response matching.

## Current gaps

The sandbox contract was probed with the configured key. NDR pages are wrapped in `data/page/per_page/total/next_page`; shipment state includes status, payment mode, next attempt, address, opt-out, and timeline. Synthetic write/readback checks verified re-attempt, address, prepaid (including its payment link), RTO, and opt-out. The public Render URL is live and its root/assets/health respond successfully. Hosted ops authentication still needs a matching test token scoped to a dedicated synthetic-data tenant. Customer delivery still needs a WhatsApp/channel provider and account credentials. Docker image execution and browser-based incognito verification remain open.
