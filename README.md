# Dellivery NDR Rescue

Single-service FastAPI pilot with SQLite, a React console served as static files, a LangGraph conversation workflow, the Dellivery TMS adapter, and an evaluation runner. The sandbox API contract was verified with authenticated reads and writes on synthetic NDRs. The local `.env` is configured for `TMS_MODE=live`. Customer message delivery remains disabled because no WhatsApp/provider integration credentials were supplied.

## Local setup

Requirements: Python 3.12. The Docker image also builds the Vite console with Node 22.

1. Keep the supplied private input pack in `data/`. That directory is ignored by Git and mounted read-only.
2. Set `DELLIVERY_TMS_KEY` in `.env`, along with distinct encryption/HMAC secrets and an ops bearer token. Do not put keys in source or logs.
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
- The live TMS adapter uses the verified endpoint shapes, retries 5xx/timeouts, honors `Retry-After`, limits requests to 30/minute per key, reuses idempotency keys, and verifies writes with shipment reads. Synthetic sandbox checks passed for re-attempt, address, prepaid, RTO, and opt-out. The persisted poll cursor resumes after rate limits.
- Customer channel delivery is disabled (`CHANNEL_MODE=disabled`). The app does not send WhatsApp messages or treat the mock sink as a real delivery provider. Set up an approved channel integration before customer outreach.
- This workspace has no deployment target or publishing credentials. The pilot has not been deployed or published to GitHub.

See [discovery](docs/discovery.md), [architecture](docs/architecture.md), and [implementation plan](docs/implementation_plan.md).
