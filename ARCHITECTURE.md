# Dellivery NDR Rescue architecture

## Runtime diagram

```mermaid
flowchart LR
    B[Browser: Ops console / customer chat] -->|HTTPS| F[FastAPI service]
    F -->|static React assets| B
    F --> A[Authenticated API routes]
    A --> W[LangGraph workflow]
    W --> X[extract: local rules or optional LLM]
    W --> S[serviceability]
    W --> P[policy and confirmation]
    P -->|confirmed action| T[TMS adapter]
    T -->|Bearer key, idempotent writes| DELLIVERY[Dellivery TMS sandbox]
    T -->|verified state| P
    F --> DB[(SQLite on persistent disk)]
    A --> DB
    W --> DB
    F -. channel mode disabled .-> CH[No live customer provider configured]
```

One container serves the React build and FastAPI. The worker runs in the same process and polls open NDR pages, processes reminder jobs, and dispatches only when `CHANNEL_MODE=mock`. In the current live TMS configuration, `CHANNEL_MODE=disabled`; queued messages are not treated as delivered.

## Request and decision flow

```mermaid
sequenceDiagram
    participant T as Dellivery TMS
    participant W as Poll worker
    participant DB as SQLite
    participant G as LangGraph
    participant L as Optional LLM
    participant C as Customer

    W->>T: GET /v1/ndr?status=open&page=...&per_page=50
    T-->>W: data, page, per_page, total, next_page
    W->>DB: Persist deduped NDR, HMAC identity, cursor, conversation
    C->>G: Inbound text (channel integration not configured)
    G->>G: extract locally, mask/skip address-shaped input
    opt Provider configured
      G->>L: Reduced intent/slot context only
      L-->>G: Strict JSON fields
    end
    G->>G: serviceability then deterministic policy
    G-->>C: Reviewed template / one-field question / confirmation
    C->>G: Explicit confirmation
    G->>T: POST documented action + Idempotency-Key
    G->>T: GET /v1/shipments/{awb}
    T-->>G: Verified state
    G->>DB: Persist outcome and append timeline
```

The customer step above describes the workflow boundary; no live WhatsApp/webhook transport is configured. `POST /api/eval/...` is an evaluation-only path and is disabled unless `EVAL_HOOKS=1`.

## Data model

All tables are SQLAlchemy models. Customer text and outcome details are encrypted with AES-GCM. Customer phone values are converted to tenant-scoped HMACs before the application persists them. Raw TMS names and phone fields are not copied into `NdrEvent` or conversation rows.

| Table | Purpose and important rules |
|---|---|
| `brand_configs` | Tenant-level brand behavior and supported action/language settings |
| `tms_credentials` | Encrypted API key per tenant; mode recorded as `live` or `mock` |
| `tms_poll_cursors` | Per-tenant `next_page`, so 2,000 records can resume over the 30/minute limit |
| `ndr_events` | Deduped TMS NDR source events; unique `(tenant_id, source_event_id)` |
| `conversations` | One conversation per NDR with owner, status, language, and assignment |
| `conversation_messages` | Encrypted inbound/outbound body and dispatch state |
| `conversation_states` | Current workflow phase and encrypted collected fields |
| `tms_operations` | Idempotency key, request fingerprint, operation state, and verification metadata; unique tenant/idempotency and logical operation keys |
| `shipment_outcomes` | Encrypted details for a verified customer action |
| `shipment_timeline_events` | Append-only local audit timeline |
| `customer_opt_outs` | Tenant-scoped HMAC suppression across all shipments |
| `human_agent_assignments` | Active and released human ownership |
| `scheduled_jobs` | Durable reminder and escalation due work |
| `evaluation_runs`, `evaluation_case_results` | Aggregate replay run and per-case evaluation data |

## Exact integration names

The TMS client protocol names are preserved: `get_ndr_by_awb`, `list_ndrs`, `is_pincode_serviceable`, `create_reattempt`, `update_address`, `start_prepaid`, `confirm_rto`, `opt_out`, and `reconcile`.

The LangGraph nodes are preserved as `extract`, `serviceability`, and `policy`. The extracted model is not allowed to call tools. Only deterministic policy can authorize an action after confirmation (STOP/opt-out is immediate).

The external TMS paths and app endpoints are listed verbatim in [README.md](README.md); this document does not rename them.

## Security boundaries

- TMS auth is `Authorization: Bearer <key>`. Keys are loaded from env and encrypted before persistence; logs do not contain keys.
- Every write uses a canonical idempotency key and the transport reuses the same key on retries. The adapter verifies accepted writes using `GET /v1/shipments/{awb}`.
- A transport timeout or lost write response triggers same-key retries then a shipment-state read. If state cannot be confirmed, the action is held for desk review and the app does not say it was booked.
- `get_ndr_by_awb` and `list_ndrs` read raw customer phone only transiently to calculate an HMAC. Names are ignored. Address-shaped inbound messages are handled locally and excluded from provider input.
- Every ops route uses bearer-token role/tenant checks. The static console itself is public; shipment data and actions remain behind authenticated APIs.
- Customer channel dispatch is disabled in live mode; no mock sink is allowed to mark messages as live delivery.

## Trade-offs

| Choice | Benefit | Cost / limit |
|---|---|---|
| FastAPI plus Vite assets in one container | One web origin, no separate frontend CORS or deployment | Frontend changes rebuild the backend image |
| SQLite with one persistent disk and one instance | Small pilot has one service and no managed DB dependency | No horizontal scaling; disk-backed Render service needs a paid plan; disk backups and restore procedures are required |
| In-memory per-key limiter in a single process | Conversation calls can outrank polling without a Redis service | It is not shared across instances; deploy remains pinned to one instance |
| Polling plus saved cursor | Recovers after webhook loss and rate-limit interruption | Event freshness depends on the polling interval and TMS pagination stability |
| Local rules plus optional OpenAI-compatible extraction | Workflow still runs if model calls fail; business policy stays deterministic | Current gold action/address accuracy has material gaps; no provider usage ledger is persisted |
| Channel disabled until provider credentials exist | Avoids fake delivery and accidental customer contact | There is no live customer inbound/outbound transport yet |

## Deployment state

`render.yaml` configures the Docker service, `/health/ready` health check, one persistent runtime disk, live TMS mode, and secret environment values. The public service is at [https://ndr-rescue-u0mu.onrender.com/](https://ndr-rescue-u0mu.onrender.com/); root, JS/CSS assets, liveness, and readiness returned 200. The hosted ops API returns 401 for the local `.env` token, so shared demo login is still pending. Use a dedicated synthetic-data TMS tenant before providing a public ops token. No browser-based incognito test has been run.
