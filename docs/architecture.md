# Architecture and domain contracts

## Proposed structure

- **API:** FastAPI + Pydantic, with production routes and separately gated evaluation routes.
- **Domain:** typed NDR, conversation, outcome, authorization, scheduling, and operation services. Deterministic state transitions and policy validation own all action decisions.
- **Persistence:** PostgreSQL through SQLAlchemy/Alembic. PostgreSQL is authoritative for event dedupe, conversation state, consent suppression, reminders, operation leases, and timeline.
- **Integration:** a tenant-scoped TMS adapter configured from environment/secret storage. A transport layer enforces a 30 requests/minute/key ceiling, timeout bounds, `Retry-After`, and exponential backoff with jitter for safe transient retries. Write uncertainty is handled by reconciliation, not blind retry.
- **AI:** interchangeable provider interface for language detection, intent/field extraction, and response drafting. PII is masked before provider calls. Provider output is schema-validated and treated as untrusted data; no direct tool execution.
- **Worker/scheduler:** durable PostgreSQL-backed due-work records with worker claims; Redis may provide queue acceleration. One reminder maximum, cancellation on STOP, and takeover/opt-out checks immediately before send.
- **Operations UI:** React + TypeScript console calling authorized backend APIs. Frontend cannot decide business eligibility or execute TMS actions.
- **Local run:** Docker Compose for API, worker, PostgreSQL, Redis, and web app; external TMS and LLM adapters are mockable.

## Main flow

1. Poll all NDR pages through the documented read API; persist each event under a unique source event key and tenant.
2. Evaluate eligibility, suppression, and existing conversation state transactionally; enqueue due outreach.
3. Store inbound/outbound messages and append timeline entries. A per-conversation lock and channel send claim prevent concurrent AI/human sends.
4. Use the LLM only to extract language, intent, and candidate fields. Validate and transition via deterministic policy. Require explicit confirmation before applicable writes.
5. Create a persistent TMS operation with stable idempotency key and request fingerprint. Execute only a documented allowlisted operation.
6. If outcome is uncertain, query/reconcile by documented operation identifier or shipment state. Never repeat an ambiguous non-idempotent write. Mark unresolved operations for human review.
7. Confirm to the customer only after the TMS result is verified; append the verified result and sanitized metadata to the timeline.

## Data model (initial normalized schema)

All rows use UUID primary keys unless a TMS identifier is needed. Timestamps are UTC `timestamptz`; tenant ID is included in unique keys and access predicates.

| Entity | Key fields and constraints |
|---|---|
| `brand_configs` | `id`, `tenant_id`, brand, enabled actions/languages, tone/config JSON; unique `(tenant_id, brand)` |
| `ndr_events` | tenant, source event ID, AWB, reason code, occurred/ingested timestamps, sanitized source metadata; unique `(tenant_id, source_event_id)`; index `(tenant_id, occurred_at)` |
| `conversations` | tenant, NDR FK, AWB, status, owner mode (`ai`, `human`, `paused`, `closed`), language/script, assigned agent, opened/updated timestamps; unique NDR FK; indexes for inbox filters |
| `conversation_messages` | conversation FK, direction, sender, protected text, redacted AI text reference/metadata, channel ID, idempotency key, sent/received timestamps; unique `(conversation_id, idempotency_key)` when present |
| `conversation_states` | conversation PK/FK, state, reason, encrypted collected structured fields, version, updated timestamp; optimistic version check |
| `shipment_outcomes` | conversation FK, outcome enum, encrypted validated details, confirmation timestamp, verification status, TMS operation FK; one current outcome per conversation (history is represented by timeline) |
| `tms_operations` | tenant, conversation/shipment, operation enum, stable key, request fingerprint, state, attempt count, lease fields, TMS reference, sanitized response metadata/error class, timestamps; unique `(tenant_id, idempotency_key)` and unique logical operation constraint where policy defines one |
| `shipment_timeline_events` | tenant, AWB, sequence, event type, actor, sanitized payload, created timestamp; unique `(tenant_id, awb, sequence)`; append-only DB permissions/trigger |
| `customer_opt_outs` | tenant, normalized customer identity hash, scope, source conversation, opted-out timestamp; unique `(tenant_id, identity_hash, scope)` |
| `human_agent_assignments` | conversation FK, agent ID, assigned/released timestamps, reason; one active assignment per conversation |
| `scheduled_jobs` | conversation FK, kind, due time, state, attempt count, claimed-until, completed/canceled timestamps; unique `(conversation_id, kind)` for reminder |
| `evaluation_runs` | dataset/version hash, config, start/end, aggregate metrics, report location; linked per-case results table stores encrypted gold/predicted outcomes and aggregate metric flags |

Message bodies and addresses require encryption/retention controls. Logs contain IDs, event types, and sanitized error classes only; no phone, address, API key, or raw message. PII masking before LLM calls uses a separately protected reversible mapping only if needed by policy; prefer no rehydration in prompts.

## Conversation state machine

`NEW → OUTREACH_PENDING → ACTIVE → RESOLVING → AWAITING_CONFIRMATION → ACTION_PENDING → VERIFYING → RESOLVED`

Alternative terminal/control states: `ESCALATED`, `CLOSED_REFUSED`, `OPTED_OUT`, `CLOSED_NO_RESPONSE`. `ACTIVE` may enter `PAUSED_HUMAN`; human release returns to `ACTIVE` only with an audit event. Conversation status is independent from shipment outcome.

- Reason-specific branches collect only needed fields: re-attempt date/slot; address line/house/landmark/pincode; COD/payment intent; not-ordered confirmation; or human request.
- Re-attempt: validate allowed date, Sunday policy, TMS-defined slots/timezone, and customer confirmation before operation creation.
- Address: validate required fields and documented TMS serviceability before write.
- COD: initiate only the documented prepaid flow; report payment only after TMS verification.
- Not ordered: ask whether a household member ordered; if customer insists no, use only the documented authorized RTO flow.
- STOP from any non-terminal state atomically records suppression, cancels scheduled/queued sends, and attempts documented TMS opt-out if supported. Outbound send path rechecks suppression immediately before dispatch.
- No response: exactly one persistent reminder, then escalation; job uniqueness prevents restart duplication.
- Refusal/abuse: close or escalate according to explicit policy; no persuasion or unauthorized offer.
- Prompt injection is treated as customer content; it cannot modify policy, tool allowlists, or state transitions.

## TMS operation ledger

States: `PENDING → CLAIMED → SENT → VERIFIED` or `UNCERTAIN → RECONCILING → VERIFIED`; terminal alternatives `FAILED_FINAL`, `NEEDS_HUMAN`, `CANCELED`. Store stable idempotency key, logical action, tenant, AWB, normalized request fingerprint, attempt timestamps, documented TMS reference, and sanitized response metadata. Do not store API keys or raw PII in operation logs.

Claims use a short lease and unique logical-operation constraint to serialize concurrent requests. An expired worker claim transitions to `UNCERTAIN`, never back to `PENDING`, because the request may already have reached TMS. For writes carrying the README-confirmed `Idempotency-Key`, the generic transport repeats only the same request with the same key. A final timeout/5xx still leaves the operation uncertain. For a lost response to a non-idempotent write, transition to `UNCERTAIN`, query/reconcile using documented capabilities, and never issue another booking until absence is established by a reliable documented method. If the API offers no safe reconciliation, stop at `NEEDS_HUMAN`; this is a TMS contract gap, not a reason to guess.

## API and security boundaries

Evaluation endpoints are mounted only when an explicit evaluation-mode environment flag is enabled. The required evaluation request includes a supplied TMS key; it must be tenant-scoped, redacted from logs, and never persisted in plaintext. Production authorization must enforce role, tenant, and conversation ownership on assignment, takeover, manual message, and AI pause/resume. Supported action names and request schemas are allowlisted in backend code from the verified TMS contract.

The provider boundary accepts only masked text and an allowlisted context (reason code, conversation phase, prior language). Provider output is a strict Pydantic schema with no tool-call field. STOP and explicit confirmation are determined locally from a STOP token and whole-message confirmation phrases; the LLM cannot set either control. Placeholder restoration occurs only in the backend. The initial regex masker covers common phone, pincode, address, email, and name patterns; it must be evaluated against the full language corpus before any third-party provider is enabled. The current wrapper does not yet detect every uncertain masking case, so provider use remains disabled pending that validation.

## Open contract questions

Exact TMS paths, auth headers, pagination tokens, event IDs, reason codes, request/response schemas, idempotency support, lookup/reconciliation capability, serviceability semantics, slot windows/timezone, payment status, RTO authorization, opt-out support, and rate-limit headers all await the supplied documentation/sandbox. No concrete TMS call is specified here.

## Source-pack findings

The supplied pack contains 2,000 NDRs and 300 gold conversations. Its README states the NDR feed is paginated at 50 records per page, polling is required because the webhook can drop events, rate limit is 30 requests/minute/key, and writes deduplicate when an `Idempotency-Key` header is sent. The kickoff confirms a pincode serviceability endpoint, prepaid payment-link flow, and opt-out endpoint exist, but does not define their contracts.

Gold outcomes add three response behaviors to the state machine: `close_politely` (no argument, offer ops contact, no write-back), `no_promise` (do not promise refunds/discounts; offer re-attempt or return), and `redirect` (steer off-topic conversation back to delivery). Gold data has 97 re-attempts, 55 address updates including 11 invalid-pincode rejection cases, 31 prepaid outcomes, 26 RTO outcomes, and 21 no-response cases. Re-attempt golds use day offsets 1 or 2 and all three slots. These fixtures are not a production traffic estimate.

The transcript says a reschedule without `Idempotency-Key` can double-book. The docs must establish whether TMS supports lookup/reconciliation after a lost response. Until then, an uncertain booking must enter human review instead of being retried.
