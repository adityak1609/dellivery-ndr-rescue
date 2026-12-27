# Dellivery NDR Rescue

An NDR pilot for missed cash-on-delivery shipments. Customers can reschedule, correct an address, request a payment link or confirm a return proposed by the desk. The delivery desk can intervene, review the shipment history and track verified outcomes. See the [evaluation evidence](docs/verification.md) and [walkthrough, incident role-play and rollout measures](docs/walkthrough.md).

**[Live simulator](https://13.205.128.39/) · [Demo desk](https://13.205.128.39/ops) · [Service health](https://13.205.128.39/healthz)**

## Test logins and reviewer access

**No account or password is required for the public demo.** Open the simulator in a private window and open the demo desk in a second tab of the same window. Both use the same browser workspace. A fresh browser profile gets a separate workspace. Use synthetic data only.

| Surface | How to access it |
|---|---|
| Customer simulator at `/` | Choose a delivery problem and reply as the shopper. Leave response loss enabled, choose an eligible slot and confirm twice. Expect one write, one check and one booking. |
| Operations demo at `/ops` | Match the tracking suffix from chat or choose **Add 6 example cases**. Select a case and choose **Take over**. The demo uses a simulated carrier. |
| Staff desk at `/ops?live` | Restricted to authorised staff with a privately provisioned `OPS_TOKEN`. There is no shared staff test login. The public desk supports the judging walkthrough. |
| Evaluation API | The evaluator supplies a disposable sandbox AWB and its own `tms_api_key` in the first POST. Use the [exact request and response formats](#api-contract). |

[Architecture and data model](ARCHITECTURE.md) · [Feature status](#feature-status) · [AI usage log](#ai-usage-log) · [Environment template](.env.example)

## Feature status

| Capability | Pilot status and limits |
|---|---|
| Failure intake | Webhook and paginated polling are implemented. Enable them with dedicated feed credentials. The anonymous demo uses synthetic events. |
| Customer conversations | English, Hindi, Hinglish and Tamil web chat, one reminder, silent STOP, handoff and brand policies. Native-script wording needs speaker review. No external WhatsApp or voice channel. |
| Carrier updates | Confirmed rescheduling, PIN-checked address correction, prepaid link requests and opt-out. Staff retain open cases after address updates, pending payments and STOP. |
| Returns | **Desk-handled.** The strict automatic-return UI check still fails on clarification. Staff can filter unconfirmed returns, take over and obtain fresh consent. The seeded return is scripted. |
| Desk and outcomes | Filters, timeline, human takeover, resolution time, rescue rate and cost per rescue. Staff record final scans and costs separately. The sandbox has no production outcome feed. |
| Evaluation | Both required POST hooks are available. Replies wait for carrier actions to finish. See [verification history](docs/verification.md) for tested paths, known failures and historical scores. |

## Setup with Python

Install Python 3.12–3.14 and [uv](https://docs.astral.sh/uv/). From a fresh checkout, run these commands in the repository root for an isolated local demo. No sandbox credentials, model, Docker or client files are needed.

```sh
uv sync --frozen
uv run --frozen --env-file .env.example uvicorn main:app --host 127.0.0.1 --port 8790 --no-access-log
```

Open [the simulator](http://127.0.0.1:8790/) and [the desk](http://127.0.0.1:8790/ops). The [example environment](.env.example) uses SQLite, enables the simulator and leaves evaluation, feed intake and inference off. Start with a clean shell because inherited environment variables can override the file. The demo generates a temporary encryption key if none is set. To reuse cases across restarts, copy the template to an ignored `.env` **before first launch**, set a stable private `RESCUE_SECRET` as described there and pass `--env-file .env`. Keep real credentials out of the example.

## Hosted pilot

The AWS Lightsail pilot runs in Mumbai on a single host with persistent PostgreSQL and a local intent classifier. When inference is unavailable, local booking, address and STOP rules remain active. The evaluation base is `https://13.205.128.39`. Review [desk procedures](docs/operations.md#returns-on-the-pilot) before handling a return. See [ARCHITECTURE.md](ARCHITECTURE.md) for the system diagram, data model, API operations and design trade-offs.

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

## Live staff desk

On the provisioning Windows account, run `.\scripts\open_desk.ps1` to open the [staff console](https://13.205.128.39/ops?live). The launcher places the locally protected login on the clipboard for 45 seconds. Paste into the console only on the verified HTTPS site. Disable clipboard history or sync before using this launcher. Use the demo desk for public judging.

A claimed case lets an operator type a reply, send a reviewed template, propose a booking or return, or hand the chat back. The customer still has to approve the recap. Record only verified physical outcomes and actual costs in the live desk.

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
| `POST /api/desk/{id}/{operation}` | Operations include `takeover`, `release`, `messages` with text or a template, `propose`, `handback` and `outcome` with a final scan and optional cost. See [operations](docs/operations.md). |
| `GET /chat` | Private customer view. The conversation capability is in the URL fragment. Staff can open the view from the live desk. No third-party chat delivery is configured. |
| `POST /api/webhooks/ndr` | Optional authenticated notification receiver for the configured feed. Acknowledges after durable enqueue. This asynchronous endpoint is separate from the synchronous eval hooks. |
| `GET /healthz` | Database connectivity and application health. |

## Why these choices

- **Consent is shipment-scoped.** One canonical case per credential namespace and AWB absorbs repeated opens. The app serialises confirmations under a shipment lock. PostgreSQL advisory locks coordinate separate processes. A write row binds a revision to one persisted key and payload before sending. The key fingerprint assumes a stable sandbox key per tenant. Key rotation and recurring delivery episodes need an explicit tenant and episode mapping before broader use.
- **Response loss is recoverable.** A complete first response proves success. A timeout, write 5xx or partial response requires a shipment read before considering another POST. A retry reuses the original key, then checks fresh state. Conflicts and exhausted retries go to ops. A recovery scan or the next turn resumes an interrupted dispatch under the same lock.
- **Deterministic conversation.** Local parsers handle day, slot, language and consent. The application uses rules and reviewed templates. The model sees a locally redacted sentence, allowed dates and a pending question. It has no TMS credentials. Code validates consent and vetoes conditional replies. Hindi and Tamil script replies await native-speaker review. Free-form language outside the parser's vocabulary may need clarification. Slots follow IST, today through day +3, excluding Sunday.
- **One deployable application.** FastAPI serves the chat assets and the API. The contained interaction needs no separate frontend server. Synchronous request handlers wait through verified write completion. SQLite is available for single-process development. Use Postgres for persistent hosting.

## AI usage log

This is a retrospective summary of project work. It excludes private prompts, customer data, credentials and model inputs.

| Period (IST) | AI assistance and decisions | How the work was checked |
|---|---|---|
| 21–23 Dec 2026 | OpenAI Codex assisted with brief reconciliation, SQL analysis, workflow design, implementation and test generation. Owner decisions set consent, opt-out and booking policies. | [Aggregate evidence](docs/evidence.md), [sandbox probes](docs/sandbox.md), fault injection and the development replay. |
| 24–25 Dec 2026 | Codex assisted with multilingual parsing, redaction, classifier integration and evaluation. The pilot uses SmolLM2 135M Instruct through llama.cpp for structured intent hints. | [Model trials and evaluation boundaries](docs/verification.md). Injected labels test routing only. The Qwen experiment did not replace the pilot model. |
| 26–27 Dec 2026 | Codex assisted with safety regressions, the desk review queue, scripted case labels, documentation and submission checks. | Public synthetic conversations, an isolated browser walkthrough and independent TMS verification after repeated confirmation. The automatic-return test remains strict. |

At runtime the classifier receives locally redacted text and limited context. It cannot call carrier tools. Code checks consent and policy, sends requests and verifies the result. Language templates supply customer replies. The current evidence does not establish a measured improvement over rules alone.

## Model and evaluation

The base Compose configuration defaults to `LLM_PROVIDER=off`. Set `LLM_PROVIDER=openai-compatible` or `llama.cpp`, `LLM_BASE_URL` including the API version, `LLM_MODEL` and, when needed, `LLM_API_KEY`. Use only approved HTTPS services or a private loopback server. The Bedrock adapter uses `LLM_PROVIDER=bedrock` with a scoped `LLM_API_KEY`, the Mumbai runtime and Qwen3 235B. See [verification](docs/verification.md) for access limitations. Keep keys in the host secret store. Never configure a personal AWS login in the app.

Run `uv run pytest tests/test_model_delta.py` with `DELTA_MODE=off`, `oracle` or `hosted`. The first mode intentionally fails for model-dependent messages. The default oracle injects the expected class to isolate the routing logic. Only hosted mode exercises a configured provider. The 40 messages were written for development before the routing change. They give no unbiased estimate of customer accuracy. The return tests use a separate offline classifier fixture when inference is disabled. Disagreement, absence and false-positive votes have explicit regression tests.

For an isolated [CPU evaluation](compose.qwen-trial.yaml), install [Qwen3 1.7B Q3_K_S](https://huggingface.co/bartowski/Qwen_Qwen3-1.7B-GGUF) as `models/intent-qwen3.gguf` and verify SHA-256 `6b7ecc78b5941d658c5fb055c7987d4f7fe5289da64bb92e99d8022c99ce81c3`. Use one randomly generated sidecar secret in both the host’s private `models/intent.key` and `LLM_API_KEY` in its root-only environment. Never reuse a cloud key. Use this profile only in an isolated test environment. There is no published model port. This small model has material limitations on novel phrases.

The optional fresh evaluation reads 50 labelled cases in the development replay format from `.private/fresh.jsonl` with `uv run python -m scripts.evaluate fresh`. Keep these files private. The fresh and held-out scorers each create a one-use lock before scoring. The 100 held-out cases were scored twice on older code, at revisions `04f137f` and `fe408cd`. Both scored 82/100. Neither score measures the current release. Do not run that partition again.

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
uv run python -m scripts.smoke_safety
```

The first command checks the deployed HTTP endpoint and independently reads TMS state. The second uses an isolated in-process client to discard a real successful response and verify that no further booking POST follows. The third checks address, payment switch, return and STOP against independent TMS reads. It requires an automated return and will fail on clarification. The fourth checks six rollout scenarios and distinguishes a verified return from clarification with no shipment change. Exit 3 flags a carrier state or event mismatch for rollback.

For the full private development replay run `uv run pytest -s tests/test_replay.py`. For the pilot return flow run `node scripts/check_ui.cjs --desk-return` with jsdom 29 on `NODE_PATH` and `RESCUE_APP_URL` set to the pilot. This checks desk takeover, a fresh recap and one verified return in the simulator. Use `node scripts/check_ui.cjs --metrics` for scan, cost per rescue, scripted label and filter checks independently of automatic returns. The default `node scripts/check_ui.cjs` retains the strict automated-return assertion. It currently fails at that assertion on the pilot. All UI checks use synthetic orders.

Run `uv run python -m scripts.evaluate dev` for the repeatable development score. All partitions use the same assertions and fake transport. Commit the application, tests and scorer first. The command checks the private manifest and input hash, reads only the chosen partition into conversations, records the Git revision and writes aggregate totals in the ignored private directory. It returns exit code 1 on a mismatch and 2 on an incomplete evaluation. Report policy exceptions separately. Never use the held-out score to adjust behaviour.

## Scope

The pilot uses a web inbox and polling in the browser. See [operating limits and production prerequisites](docs/operations.md). Chat links need an authorised distribution channel. The TMS sandbox supplies no verified final-delivery or spend feed. Leave the corresponding metrics unavailable until those inputs exist. The public deployment uses the existing Dockerfile, loopback API, an HTTPS reverse proxy and automatic restart. The single host remains a point of failure. Review billing and retention after 31 January 2027.

See [discovery](docs/discovery.md), [owner decisions](docs/review.md), [the target architecture](docs/architecture.md), [sandbox experiments](docs/sandbox.md) and [data analysis](docs/evidence.md).
