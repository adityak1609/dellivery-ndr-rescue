# Dellivery NDR Rescue

An end-to-end rescheduling pilot. A customer chooses a delivery slot, confirms the exact proposal and gets a result backed by TMS state. The desk sees the decision, any verification reads and the final booking on a shipment timeline. See the [verification report](docs/verification.md).

## Run the demo

The Windows launcher uses Docker Compose, a private PostgreSQL 17 volume and a loopback-only API. It generates local application and database secrets on first launch and keeps them protected under the current Windows user in the ignored `.private/` directory. Keep those files with the deployment.

```powershell
$env:TMS_BASE_URL = 'https://d2fx6o52qv8n2b.cloudfront.net'
.\scripts\deploy_local.ps1
```

Open [the local simulator](http://127.0.0.1:8790/). The simulator uses isolated synthetic orders. It never calls the external carrier.

1. Leave **Simulate a lost response** on. Select an available day and slot or type a reply. Try “Tomorrow morning” on a weekday when tomorrow is eligible.
2. Check that write attempts remain at zero. Change the proposed slot or confirm it.
3. The simulated TMS saves the booking and drops the response. Watch the desk verify the shipment. Expect one write, one check and one booking.
4. Repeat “yes” and verify the counts stay unchanged. Toggle the scenario off to open a fresh case. A clean success needs zero extra checks.
5. On another case, send STOP. The chat closes silently and the desk owns the open NDR.

The containers restart when the local Docker engine runs. They are unavailable when the computer or engine is off. To pause the local deployment without removing stored cases, run `docker stop dellivery-ndr-api-1 dellivery-ndr-db-1`. Run the launcher again to resume.

## API contract

The Windows launcher enables eval hooks locally. A standalone deployment enables them only when `ENABLE_EVAL_HOOKS=true`. Treat the random conversation ID as a bearer capability. Restrict evaluation access to trusted testers, disable HTTP body and URL capture at the proxy, and use TLS off loopback. Never expose a TMS credential in a link, commit, error or log.

| Endpoint | Purpose |
|---|---|
| `POST /api/eval/conversations` | Body `{"awb":"…","tms_api_key":"…"}`. Returns `{"conversation_id":"…","messages":[{"text":"…"}]}`. The case retains the supplied credential encrypted. |
| `POST /api/eval/conversations/{id}/messages` | Body `{"text":"…"}`. Returns `{"messages":[{"text":"…"}]}` after writes and any reconciliation. A suppressed turn returns `{"messages":[]}`. |
| `GET /api/eval/conversations/{id}/timeline` | Structured events, attempt flag, owner and slot. No raw customer turns or credentials. |
| `POST /api/ops/conversations/{id}/approve` | Available with eval hooks and `OPS_TOKEN`. Requires bearer auth. Approves a pending desk review following consent. |
| `GET /healthz` | Database connectivity and application health. |

## Why these choices

- **Consent is shipment-scoped.** One canonical case per credential namespace and AWB absorbs repeated opens. The app serialises confirmations under a shipment lock. PostgreSQL advisory locks coordinate separate processes. A write row binds a revision to one persisted key and payload before sending. The key fingerprint assumes a stable sandbox key per tenant. Key rotation and recurring delivery episodes need an explicit tenant and episode mapping before broader use.
- **Response loss is recoverable.** A complete first response proves success. A timeout, write 5xx or partial response requires a shipment read before considering another POST. A retry reuses the original key, then checks fresh state. Conflicts and exhausted retries go to ops. A subsequent turn recovers an interrupted dispatch. There is no unattended recovery worker in this slice.
- **Deterministic conversation.** Local parsers handle day, slot, language and consent. No LLM receives customer text. The app accepts English, Hindi, Hinglish and Tamil, with Romanised Hindi and Tamil templates. Free-form language outside the parser's vocabulary may need clarification. Slots follow IST, today through day +3, excluding Sunday.
- **One deployable application.** FastAPI serves the chat assets and the API. The contained interaction needs no separate frontend server. Synchronous request handlers wait through verified write completion. SQLite is available for single-process development. Use Postgres for persistent hosting.

## Configure a hosted instance

Build the [Dockerfile](Dockerfile) on an always-on Docker host. It runs without root, binds to `PORT` (default 8000), and exposes `/healthz`. Use a persistent Postgres database and a stable encryption key. Configure secrets in the host's secret manager. The Compose file is for loopback development.

| Setting | Meaning |
|---|---|
| `TMS_BASE_URL` | Trusted sandbox origin. Read from the environment, never from chat. No auth forwarding across redirects. |
| `DATABASE_URL` | Postgres connection string. Use TLS for a remote database. Omission selects local SQLite. |
| `RESCUE_SECRET` | Persistent Fernet key. Generate privately with `Fernet.generate_key()`. Changing it without migration breaks decryption and duplicate detection. |
| `ENABLE_EVAL_HOOKS` | Defaults off. Enable only on a trusted evaluation instance. |
| `ENABLE_DEMO` | Enables the simulator at the root. The Docker image enables it by default. |
| `DESK_APPROVAL_BRANDS` | JSON array of case-insensitive brand names. Empty by default. Second and later attempts always receive an ops flag. |
| `OPS_TOKEN` | Optional secret for desk approval. Without it, the HTTP approval route stays disabled. |

## Test and verify

Install Python 3.12–3.14 and uv. Run from the repository root.

```powershell
uv sync --frozen
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Tests default to isolated SQLite files. To run against Postgres, point `TEST_DATABASE_URL` at an empty disposable database using the `postgresql+psycopg` driver. The optional development replay requires the original private pack and frozen manifest. It checks the source checksum and decodes only development rows. The public suite skips that replay when the pack is absent.

These optional integration commands create **fresh synthetic sandbox tenants and shipments**. Use only the intended sandbox and a trusted instance with eval hooks enabled.

```powershell
$env:TMS_BASE_URL = 'https://d2fx6o52qv8n2b.cloudfront.net'
$env:RESCUE_APP_URL = 'http://127.0.0.1:8790'
uv run python -m scripts.smoke
uv run python -m scripts.lost_response
```

The first command checks the deployed HTTP endpoint and independently reads TMS state. The second uses an isolated in-process client to discard a real successful response and verify that no further booking POST follows.

## Scope

This slice implements rescheduling, STOP, escalation, desk approval and a per-case timeline. The bulk feed, automatic reminder dispatch, address and prepaid changes, returns, full ops queue and outcome metrics are later slices. Address writes remain unavailable until the required serviceability check is in place. A booking proves scheduling only. Final rescue rates require physical delivery outcomes.

See [discovery](docs/discovery.md), [owner decisions](docs/review.md), [the target architecture](docs/architecture.md), [sandbox experiments](docs/sandbox.md) and [data analysis](docs/evidence.md).
