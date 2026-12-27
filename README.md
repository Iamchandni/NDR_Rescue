# Dellivery NDR Rescue

Single-service FastAPI pilot with a React console served by FastAPI, SQLite persistence, a LangGraph workflow, and a live Dellivery TMS sandbox adapter. The public Render URL is [https://ndr-rescue-u0mu.onrender.com/](https://ndr-rescue-u0mu.onrender.com/). Root assets and health endpoints have returned 200 in HTTP checks. The hosted ops login still needs a test-only token/tenant configuration; the local token currently gets 401 from the hosted ops API.

## Setup

Requirements for local use: Python 3.12. Docker builds the frontend with Node 22.

1. Copy `.env.example` to `.env` and keep `.env` private. Keep the supplied `data/` pack local; it is git-ignored and is not copied into the deployment image.
2. Set `TMS_MODE=live`, `DELLIVERY_TMS_KEY`, `TMS_BASE_URL`, and `CHANNEL_MODE=disabled` for the current sandbox setup. Generate a fresh 32-byte URL-safe base64 `MESSAGE_ENCRYPTION_KEY`, a separate random `CUSTOMER_IDENTITY_HMAC_KEY`, and a random bearer token for `OPS_TOKENS`.
3. For a local Docker run, use `docker compose up --build`. The console and API share port 8000. SQLite uses `runtime_data`.
4. The Render service is already public. Its Blueprint is in `render.yaml`; the service uses one instance and a persistent SQLite disk. Review [Render persistent disk behavior](https://render.com/docs/disks) before changing the service configuration.

`/health/live` is liveness; `/health/ready` checks the database. API docs are at `/docs`. The static console first opens without a token; its operations APIs require a bearer token.

## Test login

There is no username/password login endpoint. The console accepts a bearer token in its sign-in screen.

| Use | Login |
|---|---|
| Local or deployed ops-admin test | Set `OPS_TOKENS` to `token|ops_admin|local-admin|tenant-id`, then enter `token` in the console. Use a newly generated token; do not reuse or publish one. |
| Read-only/agent role | Set a separate entry `token|ops_agent|agent-name|tenant-id`; use that entry's token in the console. |

For live TMS mode, `tenant-id` is `LiveTmsAdapter.tenant_for_api_key(DELLIVERY_TMS_KEY)`. The public service does not yet accept the local `.env` token (hosted ops API returned 401). Add the token to Render's `OPS_TOKENS` environment variable and redeploy. Use a dedicated synthetic-data TMS tenant before publishing a shared demo login; do not expose a token that can read real shipment/customer records. No test token is committed to this public repository.

## Feature status

| Feature | Status |
|---|---|
| TMS sandbox reads and writes | Live adapter implemented; response shapes checked against sandbox; synthetic re-attempt, address, prepaid, RTO, and opt-out writes verified by shipment reads |
| TMS pagination and limits | 50 per page, 30 requests/minute/key, `Retry-After`, 5xx/timeouts, per-key client/limiter, persisted poll cursor |
| Conversation workflow | LangGraph extraction, deterministic policy, multilingual reviewed templates, confirmation gates, STOP and handoff rules |
| PII boundary | Phone identity HMACed before persistence; name/phone omitted from adapter records; address text stays out of LLM input; corpus-wide masking recall is not proven |
| Ops console | Inbox filters, conversation/timeline, metrics, takeover/release and authenticated API |
| Customer channel | Disabled. No WhatsApp/provider credentials or inbound webhook are configured; no customer delivery is claimed |
| Evaluation hooks | Disabled by default; `EVAL_HOOKS=1` exposes the exact endpoints below. Use mock mode for the local harness |
| Web deployment | Public Render URL available; root/assets/health checks pass; ops test login and browser-based incognito check remain |
| Build checks | Python tests and Vite production build pass; Docker image build remains unverified because Docker daemon is unavailable |

Latest verified test run: `python -m pytest -q` with `TMS_MODE=mock` and `CHANNEL_MODE=disabled`: **40 passed, 1 skipped**. The Vite production build passes; local static/API smoke returned `/` 200 and `/health/ready` 200. Hosted root, assets, `/health/live`, and `/health/ready` return 200; authenticated hosted ops access is not yet verified. `python -m eval.run`: 300/300 predictions, 67.7% action accuracy, 0 safety failures, 0 duplicate-write failures. Address-line and landmark accuracy are 23.6%; pincode accuracy is 36.4%. The skipped test needs `TEST_DATABASE_URL`.

## AI usage log

The LangGraph nodes are named `extract`, `serviceability`, and `policy`. The configured OpenAI-compatible provider is optional; if `LLM_BASE_URL`, `LLM_API_KEY`, or `LLM_MODEL` is missing, `RuleBasedLocalProvider` handles extraction. The model boundary receives locally reduced intent/slot context, not the raw phone, customer name, or address. Customer-facing text comes from templates.

This app does not currently persist a per-request provider usage ledger. Console cost-per-rescued values are estimates from `LLM_COST_PER_REQUEST_INR` and `CHANNEL_COST_PER_MESSAGE_INR`, not provider billing records. For an auditable AI usage log, enable provider-side request logging with PII redaction before using a live model; no raw prompts should be logged here.

## HTTP endpoints (names preserved)

| Method and path | Purpose |
|---|---|
| `GET /v1/ndr?status=open|closed&page=1&per_page=50` | Paginated NDR events (`next_page` is null at the end) |
| `GET /v1/ndr?awb=` | NDR lookup by AWB |
| `GET /v1/shipments/{awb}` | Shipment status and timeline |
| `POST /v1/shipments/{awb}/reattempt` | Re-attempt: `date`, `slot`, `note` |
| `POST /v1/shipments/{awb}/address` | Address: `line1`, `landmark`, `city`, `pincode` |
| `POST /v1/shipments/{awb}/payment-mode` | Prepaid: `{"mode":"prepaid"}` |
| `POST /v1/shipments/{awb}/rto` | RTO with `reason` |
| `POST /v1/shipments/{awb}/opt-out` | Shipment opt-out `{}` |
| `GET /v1/pincodes/{pincode}` | Pincode validity and serviceability |
| `POST /v1/sandbox/tenants` | Sandbox tenant/key creation (`{"name":...}`) |
| `POST /v1/sandbox/ndr` | Synthetic NDR creation |
| `POST /v1/webhooks` | Optional NDR webhook registration |

TMS auth remains `Authorization: Bearer <key>`. Writes use `Idempotency-Key` and are verified using `GET /v1/shipments/{awb}`.

Operations API paths remain under `/api/ops`: `GET /inbox`, `GET /conversations/{conversation_id}`, `POST /conversations/{conversation_id}/assignment`, `POST /conversations/{conversation_id}/takeover`, `POST /conversations/{conversation_id}/ai-control`, `POST /conversations/{conversation_id}/release`, `POST /conversations/{conversation_id}/messages`, `GET /metrics`, and `PUT /integrations/tms`.

When enabled, evaluation hooks retain their exact contract:

- `POST /api/eval/conversations` with `{"awb","tms_api_key"}` returns `{"conversation_id","messages":[{"text"}]}`.
- `POST /api/eval/conversations/{id}/messages` with `{"text"}` returns `{"messages":[{"text"}]}` after actions finish.

## TMS adapter tool names (preserved)

`TmsPort` methods remain `get_ndr_by_awb`, `list_ndrs`, `is_pincode_serviceable`, `create_reattempt`, `update_address`, `start_prepaid`, `confirm_rto`, `opt_out`, and `reconcile`.

## Local checks

```powershell
$env:PYTHONPATH = "backend"
$env:TMS_MODE = "mock"
$env:CHANNEL_MODE = "disabled"
python -m pytest -q
python -m compileall -q backend eval tests
python -m eval.run
```

See [ARCHITECTURE.md](ARCHITECTURE.md) and [implementation plan](docs/implementation_plan.md).
