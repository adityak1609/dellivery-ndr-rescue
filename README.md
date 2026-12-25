# Dellivery NDR Rescue

An NDR pilot for missed cash-on-delivery shipments. Customers can reschedule, correct an address, request a payment link or confirm a return. The delivery desk can intervene, review the shipment history and track verified outcomes. See the [evaluation evidence](docs/verification.md) and [walkthrough, incident role-play and rollout measures](docs/walkthrough.md).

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
6. Change the failure reason in the heading. Choose **Address issue**, try the unserved PIN and confirm. Expect zero writes. Send the synthetic correction `123456`, review the new recap and confirm again. Try **Cash unavailable** for a pending link or **Delivery declined** to distinguish recognising an order from consenting to return.
7. Start a new conversation and open [Ops desk](http://127.0.0.1:8790/ops) in a second tab in the same browser. Match the AWB suffix, take over and send a reviewed reply. Return to the chat and reply as the customer. The bot stays paused. Return to the desk queue when finished.
8. **Add 6 example cases** creates synthetic conversations and two simulated final outcomes. Test search, owner, language, reason, attempt and state filters. Metrics apply to the entire workspace. The two final examples illustrate one delivery, one return and ₹6 total spend. Real costs and final outcomes are unavailable without independent data.

The containers restart when the local Docker engine runs. They are unavailable when the computer or engine is off. To pause the local deployment without removing stored cases, run `docker stop dellivery-ndr-api-1 dellivery-ndr-db-1`. Run the launcher again to resume.

## API contract

The Windows launcher enables eval hooks locally. A standalone deployment enables them only when `ENABLE_EVAL_HOOKS=true`. Treat the random conversation ID as a bearer capability. Restrict evaluation access to trusted testers, disable HTTP body and URL capture at the proxy, and use TLS off loopback. Never expose a TMS credential in a link, commit, error or log.

| Endpoint | Purpose |
|---|---|
| `POST /api/eval/conversations` | Body `{"awb":"…","tms_api_key":"…"}`. Returns `{"conversation_id":"…","messages":[{"text":"…"}]}`. The case retains the supplied credential encrypted. |
| `POST /api/eval/conversations/{id}/messages` | Body `{"text":"…"}`. Returns `{"messages":[{"text":"…"}]}` after writes and any reconciliation. A suppressed turn returns `{"messages":[]}`. |
| `GET /api/eval/conversations/{id}/timeline` | Structured events, attempt flag, owner and slot. No raw customer turns or credentials. |
| `POST /api/ops/conversations/{id}/approve` | Requires `OPS_TOKEN` bearer auth. Approves a pending desk review following consent. |
| `GET /ops` | Browser-scoped synthetic workspace. Open `/ops?live` for the staff desk with a configured token. |
| `GET /api/desk`, `GET /api/desk/{id}` | Queue, metrics and protected conversation detail. Live calls require the staff token and a random 48-character lowercase hex `X-Desk-Session`. A demo workspace header always scopes access to that simulated workspace. |
| `POST /api/desk/{id}/{operation}` | Operations include `takeover`, `release`, `messages` with an allowed template identifier and `outcome` with an independent final result. See [operations](docs/operations.md). |
| `GET /chat` | Private customer view. The conversation capability is in the URL fragment. Staff can open the view from the live desk. No third-party chat delivery is configured. |
| `POST /api/webhooks/ndr` | Optional authenticated notification receiver for the configured feed. Acknowledges after durable enqueue. This asynchronous endpoint is separate from the synchronous eval hooks. |
| `GET /healthz` | Database connectivity and application health. |

## Why these choices

- **Consent is shipment-scoped.** One canonical case per credential namespace and AWB absorbs repeated opens. The app serialises confirmations under a shipment lock. PostgreSQL advisory locks coordinate separate processes. A write row binds a revision to one persisted key and payload before sending. The key fingerprint assumes a stable sandbox key per tenant. Key rotation and recurring delivery episodes need an explicit tenant and episode mapping before broader use.
- **Response loss is recoverable.** A complete first response proves success. A timeout, write 5xx or partial response requires a shipment read before considering another POST. A retry reuses the original key, then checks fresh state. Conflicts and exhausted retries go to ops. A recovery scan or the next turn resumes an interrupted dispatch under the same lock.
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
| `SLOT_ENDS_IST` | Morning, afternoon and evening end times in India, default `12:00,16:00,20:00`. Use three increasing 24-hour times. Each slot closes at the stated minute, including while waiting for consent, desk approval or a retry. |
| `OPS_TOKEN` | Private staff credential for all live pilot cases, approvals and web chat. Leave unset on the public simulator. |
| `BRAND_POLICIES` | Optional JSON per brand. Controls greeting tone, actions and languages. |
| `REMINDER_AFTER_SECONDS`, `HANDOFF_AFTER_REMINDER_SECONDS` | Proposed pilot defaults of 1,200 seconds from opener and another 2,400 seconds from the reminder. |
| `FEED_TMS_KEY`, `FEED_WEBHOOK_TOKEN` | Optional dedicated intake credential and distinct webhook bearer secret. Leave unset for the demo and normal eval. Enabling the feed starts processing open NDRs. |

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
uv run python -m scripts.smoke_actions
```

The first command checks the deployed HTTP endpoint and independently reads TMS state. The second uses an isolated in-process client to discard a real successful response and verify that no further booking POST follows. The third checks address, payment switch, return and STOP against independent TMS reads.

For the full private development replay run `uv run pytest -s tests/test_replay.py`. For the local two-screen smoke test run `node scripts/check_ui.cjs` with jsdom 29 available on `NODE_PATH`. It exercises the running deployment with synthetic orders only.

The offline scorer accepts `uv run python -m scripts.evaluate dev` or, only for a frozen release, `uv run python -m scripts.evaluate holdout`. Both use the same assertions and fake transport. Commit the application, tests and scorer first. The command checks the private manifest and input hash, reads only the chosen partition into conversations, records the Git revision and writes aggregate totals in the ignored private directory. It returns exit code 1 on a mismatch and 2 on an incomplete evaluation. Report policy exceptions separately. Never use the held-out score to adjust behaviour.

## Scope

The pilot uses a web inbox and polling in the browser. See [operating limits and production prerequisites](docs/operations.md). Chat links need an authorised distribution channel. The TMS sandbox supplies no verified final-delivery or spend feed. Leave the corresponding metrics unavailable until those inputs exist. A public always-on deployment is still pending.

See [discovery](docs/discovery.md), [owner decisions](docs/review.md), [the target architecture](docs/architecture.md), [sandbox experiments](docs/sandbox.md) and [data analysis](docs/evidence.md).
