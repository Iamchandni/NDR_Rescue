# Implementation plan

## Implementation status

The application-side work for Phases 1 through 5 is implemented against local PostgreSQL/Redis services, a seeded mock TMS, and a mock messaging sink. This is a runnable local pilot scaffold, not a live Dellivery pilot: Phase 0's contract gate remains open, so the live adapter and customer messaging channel are intentionally absent. Phase 5 runtime acceptance is also open until PostgreSQL, Redis, and the frontend can be exercised in an environment with the required services and dependencies.

| Phase | Local implementation | Live or runtime status |
|---|---|---|
| 0. Contract and artifact review | Source pack reviewed; assumptions and gaps documented | Dellivery API contract and operational policy sign-off pending |
| 1. Foundation | API, schema, migrations, auth, encryption, worker, console scaffold | Migration and Compose startup not run; Docker daemon unavailable |
| 2. TMS and ingestion | Safe generic transport, rate limiter, operation ledger, mock adapter, polling, outbox | Live adapter blocked on verified paths, payloads, auth, and reconciliation contract |
| 3. Conversations and safety | Deterministic policy, local extraction, masking, templates, STOP, takeover | Live LLM and TMS actions disabled; masking recall not established over the full corpus |
| 4. Console and evaluation | Operations API/UI, evaluation routes and structured scorer | Gold data validates (300 cases); prediction metrics are unscored without predictions |
| 5. Verification and pilot readiness | Unit/integration coverage and deployment/runbook notes | PostgreSQL integration, frontend build, and end-to-end Compose flow remain unverified |

## Phase 0: contract and artifact review (source review complete; TMS contract pending)

- Source pack inspected: client brief, kickoff transcript, README, 2,000 NDR records, and all 300 gold cases.
- Obtain accessible TMS API documentation/sandbox and verify every read/write, auth, pagination, idempotency, reconciliation, serviceability, scheduling, and opt-out contract.
- Review `discovery.md`, `architecture.md`, and this plan; resolve assumptions and sign off on metrics and policy.
- **Gate:** do not implement real TMS actions until contracts are evidenced.

## Phase 1: foundation

- Scaffold FastAPI, React/TypeScript, SQLAlchemy models, Alembic migrations, typed config, Docker Compose, health checks, structured redacted logging, and auth/tenant boundary.
- Add PostgreSQL schema constraints, timeline append-only controls, durable jobs, and repository/service interfaces.
- Verify schema migration and local compose startup.

### Progress

- API/configuration shell, PostgreSQL model metadata, initial migration, worker loop, authenticated operations API, encrypted message storage, and operations console are present.
- Persistent tables cover NDRs, conversations/messages/state, outcomes, encrypted TMS credentials, TMS operations, append-only timeline, opt-outs, assignments, scheduled jobs, and evaluation runs/cases.
- Tenant-scoped bearer tokens and role checks protect operations APIs. Customer messages, structured state/outcomes, evaluation cases, and TMS keys use AES-GCM ciphertext; opt-out identity uses a tenant-scoped HMAC.
- 27 unit tests pass; one PostgreSQL integration test is present and skips unless `TEST_DATABASE_URL` is configured. Python compilation and `docker compose config` pass.
- Runtime migration and PostgreSQL readiness remain unverified because the Docker daemon is unavailable and local `psycopg` is missing. The frontend build remains unverified because npm dependencies are not cached.

## Phase 2: TMS adapter and ingestion

- Implement only verified endpoint contracts; tenant/key configuration, pagination, 30/minute/key limiter, timeout and transient retry policy, `Retry-After`, and sanitized errors.
- Implement persistent operation ledger and reconciliation for uncertain writes; use contract-supported idempotency only.
- Poll NDR feed, deduplicate, persist, and create eligible outreach jobs. Add adapter mocks.

### Progress

- Generic HTTP transport is implemented without endpoint paths. Safe reads retry on transient failures; writes retry only with a non-empty idempotency key and reuse the same key. `Retry-After`, exponential backoff, and jitter are supported.
- A Redis-backed atomic rolling-window limiter is implemented at 30 requests per 60 seconds, keyed by a hash of the credential so the API key is not used in Redis key names.
- The operation ledger has locked state transitions, leased claims, and expired-claim-to-uncertain handling. It never puts an expired claim back in the send queue.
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
- Live model/provider, exact live TMS writes, and complete PII recall validation remain pending.

## Phase 4: operations console and evaluation

- Build inbox filters, conversation/timeline/outcome panels, assignment, takeover, manual messaging, pause/resume, and metric views.
- Implement evaluation-only endpoints exactly as specified and hide them when the flag is false.
- Implement reproducible 300-case runner, gold comparison, machine-readable report, and human summary.

### Progress

- Operations APIs and UI cover filtered inbox, conversation detail, encrypted messages, outcome, timeline, assignment, takeover/release, AI pause/resume, manual queueing, and persisted metrics.
- Evaluation endpoints are included only when `EVALUATION_MODE=true`; they use the local mock TMS and match the requested request/response shape. Supplied sandbox keys are encrypted at rest and not logged.
- Added structured scoring for action, address, pincode, slot/day, language, confirmation, STOP, reminders, TMS action, and duplicate writes. Natural-language response text is not compared.
- All 300 gold cases validate. A score report still needs pipeline predictions; none are available yet.

## Phase 5: verification and pilot readiness

- Add unit/integration coverage for all 20 required scenarios and every provided gold case; use synthetic PII and mocked external systems.
- Verify operational metrics definitions, concurrency/idempotency, restart-safe reminders, opt-out race handling, and Docker Compose demo flow.
- Document API, deployment, demo, known TMS gaps, and incident/reconciliation procedures.
- Create/publish a public GitHub repository only when repository credentials and publishing authorization are available; deployment requires an agreed target and secrets.

### Progress

- Added unit coverage for policy, multilingual local extraction, STOP/confirmation, serviceability, mock pagination/idempotency, transport retries, PII masking, auth, and evaluation schema/metrics.
- Added a PostgreSQL constraint integration test; it was skipped because `TEST_DATABASE_URL` is not configured. The local test result is 27 passed, 1 skipped.
- The full 300-case dataset validates, but there is no configured live LLM provider and no prediction artifact, so outcome accuracy is not yet measured.
- Docker Compose configuration validates, but runtime services and the React build were not verified: Docker daemon is unavailable and npm dependencies are not cached.
- Public GitHub publication and live TMS/channel integration remain blocked by missing credentials/contracts.

## Acceptance criteria

- No undocumented TMS contract or action is implemented.
- An NDR is ingested once; a logical re-attempt cannot create duplicate bookings under retries or concurrent requests.
- An uncertain non-idempotent write is reconciled or held for human review; it is never blindly repeated.
- Customer outcome messages follow verified TMS state; STOP suppresses all queued/future automated sends.
- AI and human outbound messages are serialized; takeover and assignments are auditable.
- Evaluation output is deterministic for a fixed dataset/provider/config, reports each required metric, and never uses exact natural-language response matching.

## Known blockers at plan creation

The supplied TMS host/API docs could not be accessed by available web/network tools. The pack README documents sandbox bootstrap as `POST /v1/sandbox/tenants` and confirms 50 NDR records per page, a webhook that may drop events, a 30-requests/minute/key limit, and support for the `Idempotency-Key` header. These facts do not define remaining endpoint contracts or safe uncertain-write reconciliation. The full gold dataset is available locally. Live TMS writes, real serviceability/scheduling/payment/RTO/opt-out, and lost-response reconciliation remain blocked; local behavior uses explicitly labeled mocks. The Docker daemon and frontend dependency cache are unavailable, so Compose runtime and browser build verification are open.
