# Dellivery NDR Rescue

Local pilot implementation for NDR recovery. It includes a FastAPI backend, PostgreSQL schema and Alembic migration, persistent polling/outbox/reminder worker, a responsive operations console, deterministic safety policy, PII masking boundary, structured evaluation runner, and local mock TMS/message adapters.

Live Dellivery TMS and customer messaging integrations are not enabled because their API contracts were inaccessible. The mock adapters never contact customers.

## Local setup

Requirements: Docker Compose v2, Python 3.12 for local checks, and Node 22 for a local frontend build.

1. Copy `.env.example` to `.env`.
2. Generate separate random values for `MESSAGE_ENCRYPTION_KEY` and `CUSTOMER_IDENTITY_HMAC_KEY`:

   ```powershell
   python -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
   ```

3. Set both keys in `.env`. Do not reuse the message encryption key as the HMAC key.
4. Put the pilot `ndr_events.jsonl` file in the local `data` directory. `data/` is ignored by Git.
5. Set `OPS_TOKENS` to `token|ops_admin|subject|tenant`. For mock TMS, tenant is derived from the sandbox key; see the example below.

Start services and apply the schema:

```powershell
docker compose up --build -d db redis
docker compose run --rm api alembic upgrade head
docker compose up --build
```

- Operations console: http://localhost:5173
- API documentation: http://localhost:8000/docs
- Liveness: http://localhost:8000/health/live
- Database readiness: http://localhost:8000/health/ready

The `.env.example` token is local-development-only. Replace it before sharing the machine. The worker polls and dispatches through a local mock sink and never sends real messages.

## Mock tenant and evaluation mode

The mock TMS derives an isolated tenant ID from each key. To calculate it without putting the key in command history:

```powershell
$env:PYTHONPATH = "backend"
python -c "from getpass import getpass; from ndr_rescue.tms.mock import MockTmsAdapter; print(MockTmsAdapter.tenant_for_api_key(getpass('Mock TMS key: ')))"
```

Use that value as the fourth field in `OPS_TOKENS`. To enable the required evaluation routes, set `EVALUATION_MODE=true`; routes are absent from OpenAPI when the flag is false. Evaluation uses `TMS_MODE=mock`, the NDR seed in `data/`, and the supplied `tms_api_key` only for mock tenant selection. It is not a live TMS call.

`REMINDER_DELAY_MINUTES` remains unset until operations provides a reminder timing policy. The mock timezone is configurable with `MOCK_TMS_TIMEZONE`; this value is not a claim about the live TMS timezone.

## Evaluation runner

The gold dataset validator checks the provided JSONL without printing customer turns. To score structured predictions:

```powershell
$env:PYTHONPATH = "backend"
python -m ndr_rescue.evaluation --dataset path\to\sample_conversations.jsonl --predictions path\to\predictions.jsonl --json-report reports\evaluation.json --summary reports\evaluation.txt
```

The prediction schema is `StructuredPrediction` in `backend/ndr_rescue/evaluation.py`. It scores action, address, pincode, slot/day, language, confirmation, STOP, reminder, TMS action, and duplicate-write behavior. Generated prose is not compared by exact string equality. Reports contain aggregates only.

## Backend checks

```powershell
$env:PYTHONPATH = "backend"
python -m pytest -q
python -m compileall -q backend tests
```

Current local test suite: 27 passing tests, 1 PostgreSQL integration test skipped without `TEST_DATABASE_URL`. `docker compose config` also passes. Runtime database migration could not be exercised here because Docker Desktop is not running and local `psycopg` is unavailable. Frontend dependency installation/build could not be verified because the npm cache lacks required packages and network access is unavailable.

## Security and integration boundaries

- Operations API calls require tenant-scoped bearer tokens and role checks.
- Message text, structured state/outcomes, evaluation outcomes, and TMS credentials are AES-GCM encrypted at rest. Phone numbers are HMACed while the mock seed is loaded and are not retained in the adapter or persisted.
- The generic TMS transport includes the README-confirmed 30/minute limit, transient retry, `Retry-After`, and idempotency-key safeguards. Exact TMS paths/payloads and uncertain-write reconciliation remain unavailable.
- PII masking covers common phone, pincode, address, email, and name patterns, with local address extraction. Corpus-wide masking recall has not been proven, so no third-party LLM provider is enabled.
- The evaluation mock and message sink are local test doubles, not production integrations.

See [discovery](docs/discovery.md), [architecture](docs/architecture.md), and [implementation plan](docs/implementation_plan.md).
