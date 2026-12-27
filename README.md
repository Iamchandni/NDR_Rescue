# Dellivery NDR Rescue

Single-service FastAPI pilot scaffold with SQLite, a React console served as static files, a LangGraph conversation workflow, a mock TMS, and an evaluation runner. Live TMS and customer channel integrations are not enabled: the sandbox documentation could not be reached to verify response shapes, authentication, or write reconciliation. No customer messages are sent by the mock channel.

## Local setup

Requirements: Python 3.12. The Docker image also builds the Vite console with Node 22.

1. Keep the supplied private input pack in `data/`. That directory is ignored by Git and excluded from the image build context except for the read-only runtime mount.
2. Copy `.env.example` to `.env`. Generate a URL-safe base64 encryption key with `python -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`, and a separate random HMAC secret. Replace the sample ops token and all key placeholders.
3. Start the one-service app:

   ```powershell
   docker compose up --build
   ```

The app is at http://localhost:8000, API docs at http://localhost:8000/docs, liveness at `/health/live`, and readiness at `/health/ready`. SQLite data is stored in the `runtime_data` Docker volume. Docker runtime/build has not been verified in this environment.

For a local Python run, install the project, set `PYTHONPATH=backend`, configure the same environment variables, and run `uvicorn ndr_rescue.main:app --reload`.

## Evaluation

The required evaluation hooks are disabled by default. Set `EVAL_HOOKS=1` to expose `POST /api/eval/conversations` and `POST /api/eval/conversations/{id}/messages`. They use the mock TMS and are not a live channel.

Run the supplied 300-case fixed-clock replay:

```powershell
$env:PYTHONPATH = "backend"
python -m eval.run
```

It prints overall, per-language, and per-action action accuracy, other structured metrics, mismatch count, safety failures, and duplicate-write failures. JSON and text reports are written under ignored `reports/`.

## Checks

```powershell
$env:PYTHONPATH = "backend"
python -m pytest -q
python -m compileall -q backend eval tests
```

Latest run: 38 passed and 1 skipped. The replay covered 300/300 records; action accuracy was 67.7%, with 0 safety failures and 0 duplicate-write failures. Address-field accuracy is incomplete. See `docs/implementation_plan.md` for phase status and blockers.

## Safety and operating limits

- Operations APIs require bearer-token authentication and role/tenant checks.
- Message and structured customer data are encrypted at rest; phone identities are stored as tenant-scoped HMACs. PII masking and local address parsing are applied at the LLM boundary. Corpus-wide masking recall has not been proven.
- The configured LLM client receives locally reduced intent/slot data and can be omitted; rules continue to operate without it. Customer-facing messages use templates.
- Cost defaults are assumptions, not supplier quotes: ₹0.05 per LLM request and ₹0.20 per outbound channel message. The console labels these estimates.
- The generic TMS transport handles retries, `Retry-After`, a 30/minute per-key limiter, and idempotency headers. It defines no live endpoint contracts. Live writes, reconciliation, delivery confirmation, and WhatsApp delivery remain unverified and disabled.
- This workspace has no deployment target or publishing credentials. The pilot has not been deployed or published to GitHub.

See [discovery](docs/discovery.md), [architecture](docs/architecture.md), and [implementation plan](docs/implementation_plan.md).
