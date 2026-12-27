# Implementation plan

## Implementation status

Application work through the local pilot is implemented against SQLite and the verified Dellivery TMS sandbox API. The local `.env` selects live TMS mode; customer channel delivery stays disabled because no provider credentials/account are configured. Docker runtime and browser build acceptance remain open.

| Phase | Local implementation | Live or runtime status |
|---|---|---|
| 0. Contract and artifact review | Source pack reviewed; sandbox contract probed with the tenant key | Synthetic sandbox read/write checks completed |
| 1. Foundation | API, SQLite schema, auth, encryption, worker, static console serving | Compose runtime not run; Docker daemon unavailable |
| 2. TMS and ingestion | Verified live adapter, per-key limiter/client, operation ledger, persisted poll cursor, mock adapter | Synthetic write/readback checks pass; live customer ingest is not running unattended |
| 3. Conversations and safety | Deterministic policy, local extraction, masking, templates, STOP, takeover | Live TMS actions enabled; customer channel disabled; masking recall not established over the full corpus |
| 4. Console and evaluation | Operations API/UI, evaluation hooks, fixed-clock replay and structured scorer | 300-case replay ran: 67.7% action accuracy; 0 safety and duplicate-write failures; address field accuracy remains low |
| 5. Verification and pilot readiness | Tests, Docker single-service packaging, runbook and gap documentation | Docker build/runtime and browser build remain unverified; no deployment target supplied |

## Phase 0: contract and artifact review (source review and sandbox contract verified)

- Source pack inspected: client brief, kickoff transcript, README, 2,000 NDR records, and all 300 gold cases.
- Verify sandbox auth, NDR pagination and lookup, shipment reads, serviceability, write payloads, and write readback using synthetic records.
- Review `discovery.md`, `architecture.md`, and this plan; resolve assumptions and sign off on metrics and policy.
- **Gate:** use synthetic sandbox NDRs for contract testing; do not test writes on customer-owned shipments.

## Phase 1: foundation

- Scaffold FastAPI, React/TypeScript, SQLAlchemy models, Alembic migrations, typed config, Docker Compose, health checks, structured redacted logging, and auth/tenant boundary.
- Add PostgreSQL schema constraints, timeline append-only controls, durable jobs, and repository/service interfaces.
- Verify schema migration and local compose startup.

### Progress

- API/configuration shell, SQLite model metadata, initial migration, worker loop, authenticated operations API, encrypted message storage, and operations console are present.
- Persistent tables cover NDRs, conversations/messages/state, outcomes, encrypted TMS credentials, TMS operations, append-only timeline, opt-outs, assignments, scheduled jobs, and evaluation runs/cases.
- Tenant-scoped bearer tokens and role checks protect operations APIs. Customer messages, structured state/outcomes, evaluation cases, and TMS keys use AES-GCM ciphertext; opt-out identity uses a tenant-scoped HMAC.
- 38 tests pass; one PostgreSQL integration test is skipped without `TEST_DATABASE_URL`. Python compilation and `docker compose config --quiet` pass.
- Compose uses one FastAPI/SQLite service and a persistent named volume. Docker runtime and the frontend build remain unverified because Docker is unavailable and npm dependencies are not cached.

## Phase 2: TMS adapter and ingestion

- Implement only verified endpoint contracts; tenant/key configuration, pagination, 30/minute/key limiter, timeout and transient retry policy, `Retry-After`, and sanitized errors.
- Implement persistent operation ledger and reconciliation for uncertain writes; use contract-supported idempotency only.
- Poll NDR feed, deduplicate, persist, and create eligible outreach jobs. Add adapter mocks.

### Progress

- Generic HTTP transport is implemented without endpoint paths. Safe reads retry on transient failures; writes retry only with a non-empty idempotency key and reuse the same key. `Retry-After`, exponential backoff, and jitter are supported.
- A per-key rolling-window limiter is implemented at 30 requests per 60 seconds; key identity is hashed and kept out of logs. Conversation work takes priority over polling.
- The operation ledger has locked state transitions, leased claims, expired-claim-to-uncertain handling, a per-NDR logical re-attempt constraint, and canonical idempotency keys.
- Tests cover retry timing, repeated idempotent write after timeout, no retry for a non-idempotent write timeout, hashed limiter key, and uncertain-operation transition rules.
- **Still blocked:** endpoint paths, auth/header construction, NDR pagination shape, shipment lookup, serviceability, payment, RTO, opt-out, and TMS reconciliation. No live TMS call is enabled.
- A local mock adapter, 50-record pagination, encrypted tenant credentials, all-pages polling, NDR dedupe, mock idempotent writes, and a local mock message sink are implemented. The mock sink never contacts customers.
- Durable outbox dispatch and one-reminder scheduling use PostgreSQL rows. The reminder delay stays unset until operations chooses a value.

## Phase 3: deterministic conversations and safety

- Implement reason-specific state machine, confirmation rules, language/script handling, validation, STOP, refusal, one-reminder scheduling, and takeover locks.
- Add interchangeable structured LLM provider for language/intent/field extraction and response drafting; mask PII and validate every output.
- Add authorized TMS actions and verify-before-confirm behavior.

### Progress

- Typed reason, intent, slot, phase, and action schemas reject unknown fields/actions. The policy engine proposes actions and cannot call tools.
- Re-attempts enforce offsets 0–3 and Sunday exclusion; address updates require a valid six-digit pincode and a serviceability result. Action requests require a second-step confirmation.
- STOP and confirmation are checked locally; STOP persists suppression and cancels queued reminders/outbound messages. Sender ownership is checked under conversation locks.
- Added a strict extraction schema, local rule provider for mock mode, Hindi/Hinglish/Tamil/English templates, and PII masking/local address extraction. No third-party model is enabled; corpus-wide PII recall is not proven.
- Conversation state, message bodies, and outcome details are encrypted at rest. Mock TMS actions are verified before the evaluation response claims completion.
- Live sandbox writes were exercised on synthetic records and verified with shipment reads. Live customer messaging and complete PII recall validation remain pending.

## Phase 4: operations console and evaluation

- Build inbox filters, conversation/timeline/outcome panels, assignment, takeover, manual messaging, pause/resume, and metric views.
- Implement evaluation-only endpoints exactly as specified and hide them when the flag is false.
- Implement reproducible 300-case runner, gold comparison, machine-readable report, and human summary.

### Progress

- Operations APIs and UI cover filtered inbox, conversation detail, encrypted messages, outcome, timeline, assignment, takeover/release, AI pause/resume, manual queueing, and persisted metrics.
- Evaluation endpoints are included only when `EVALUATION_MODE=true`; they use the local mock TMS and match the requested request/response shape. Supplied sandbox keys are encrypted at rest and not logged.
- Added structured scoring for action, address, pincode, slot/day, language, confirmation, STOP, reminders, TMS action, and duplicate writes. Natural-language response text is not compared.
- The fixed-clock `python -m eval.run` replay produced predictions for all 300 records. Action accuracy is 67.7%; address line and landmark accuracy are 23.6%, pincode accuracy 36.4%, and slot/day accuracy 75.3%. Safety failures and duplicate-write failures are both zero. Mismatches are retained in ignored local reports.

## Phase 5: verification and pilot readiness

- Add unit/integration coverage for all 20 required scenarios and every provided gold case; use synthetic PII and mocked external systems.
- Verify operational metrics definitions, concurrency/idempotency, restart-safe reminders, opt-out race handling, and Docker Compose demo flow.
- Document API, deployment, demo, known TMS gaps, and incident/reconciliation procedures.
- Create/publish a public GitHub repository only when repository credentials and publishing authorization are available; deployment requires an agreed target and secrets.

### Progress

- Tests cover policy, multilingual local extraction, STOP/confirmation, serviceability, mock pagination/idempotency, transient HTTP errors and total budget, PII masking, auth, and evaluation. Current suite result is 38 passed, 1 skipped.
- The fixed-clock replay covers all 300 records; exact metrics are printed and saved by `python -m eval.run`. Address-field extraction remains a material accuracy gap.
- `docker compose config --quiet` passes. Docker build/runtime and React production build were not run successfully in this environment (Docker daemon unavailable; npm dependencies unavailable offline).
- Public GitHub publication and live TMS/channel integration remain blocked by missing credentials/contracts.

## Acceptance criteria

- No undocumented TMS contract or action is implemented.
- An NDR is ingested once; a logical re-attempt cannot create duplicate bookings under retries or concurrent requests.
- An uncertain non-idempotent write is reconciled or held for human review; it is never blindly repeated.
- Customer outcome messages follow verified TMS state; STOP suppresses all queued/future automated sends.
- AI and human outbound messages are serialized; takeover and assignments are auditable.
- Evaluation output is deterministic for a fixed dataset/provider/config, reports each required metric, and never uses exact natural-language response matching.

## Known blockers at plan creation

The sandbox contract was probed with the configured key. NDR pages are wrapped in `data/page/per_page/total/next_page`; shipment state includes status, payment mode, next attempt, address, opt-out, and timeline. Synthetic write/readback checks verified re-attempt, address, prepaid (including its payment link), RTO, and opt-out. The live adapter is implemented and local mode selects live. Customer delivery still needs a WhatsApp/channel provider and account credentials. Docker daemon and frontend dependency cache are unavailable, so container startup and browser build verification are open. No deploy target or GitHub publishing credentials were supplied.
