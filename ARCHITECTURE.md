# Dellivery NDR Rescue architecture

A shopper can change a proposed delivery window before confirming. The service must send only the latest authorised instruction, recognise an already applied change after a lost reply and give staff enough evidence to investigate a dispute.

## Running system

```mermaid
flowchart TD
    T[Carrier TMS] -->|Webhook| I[Durable inbox]
    T -->|Paginated polling| I
    I -->|Check current shipment| F[FastAPI conversation service]
    E[Evaluation client] -->|Synchronous POST| F
    C[Customer web chat] <--> F
    D[Operations desk] <-->|Claim, propose, review| F
    F -->|Redacted message and context| M[Optional intent classifier]
    M -->|Structured prediction| F
    F -->|State, consent and action key| P[(PostgreSQL)]
    F -->|Authorised action| G[TMS gateway]
    G -->|Write or check current state| T
    G -->|Verified result or review| F
    F -->|Template reply after processing| E
    F -->|Demo workspace only| S[Simulated carrier]
```

The AWS pilot runs FastAPI, PostgreSQL and local llama.cpp on one Lightsail host in Mumbai. Nginx terminates HTTPS. FastAPI serves the HTML, CSS, JavaScript and JSON API on the same origin. The desk refreshes about every four seconds. The simulator has a browser-scoped workspace and simulated carrier. Evaluation requests use the trusted `TMS_BASE_URL` and the credential supplied for that conversation.

[App routes](rescue/app.py) create the [conversation service](rescue/service.py). Background loops handle intake, recovery and reminders. A webhook acknowledges durable enqueue. The evaluation message handler calls `flow.turn` synchronously and waits through any carrier write and reconciliation. An uncertain result goes to the desk without a success claim.

## Contracts and names

Enable the evaluation routes with `ENABLE_EVAL_HOOKS=true`. Use the supplied sandbox key only for the corresponding case. The random ID is a private conversation capability. Replace `{id}` with the returned `conversation_id`.

| Method and path | Input | Output |
|---|---|---|
| `POST /api/eval/conversations` | `{"awb":"…","tms_api_key":"…"}` | `{"conversation_id":"…","messages":[{"text":"…"}]}` |
| `POST /api/eval/conversations/{id}/messages` | `{"text":"…"}` | `{"messages":[{"text":"…"}]}` or `{"messages":[]}` when silent |

[Gateway](rescue/tms.py) reads use `GET /v1/ndr`, `GET /v1/shipments/{awb}` and `GET /v1/pincodes/{pincode}`. The [sandbox API](https://d2fx6o52qv8n2b.cloudfront.net/) documents five shipment writes. They use `POST /v1/shipments/{awb}/{action}` with the exact action names below. Only the application can invoke these operations.

| Action | Evidence of success | Ownership |
|---|---|---|
| `reattempt` | Scheduled shipment with matching date and slot | Fulfilment handles the next attempt |
| `address` | Matching line, city, PIN and landmark after a successful serviceability lookup | Desk follows the open NDR |
| `payment-mode` | Prepaid pending with a payment link | Desk follows payment and delivery |
| `rto` | Confirmed return | Desk obtains fresh consent for the pilot. A physical return scan is separate |
| `opt-out` | Carrier records suppression | Local silence starts immediately. The desk retains the open shipment |

## Data model

The [SQLAlchemy models](rescue/store.py) use the shipment ID as the conversation ID. The unique reference is a keyed fingerprint of the tenant and AWB. The tenant is derived from the configured host and credential. Reopening the same shipment under the same credential returns the existing case.

| Table | Relationship and purpose |
|---|---|
| `shipments` | One row per unique reference. Stores encrypted AWB and credential, tracking suffix, brand, reason, attempt, language, phase, current slot, revision and suppression flags. |
| `case_context` | At most one row per shipment. Holds the encrypted address, proposed action, timing fields, operator and demo workspace. |
| `chat` | Many ordered messages per shipment. Encrypted content stays separate from the timeline. |
| `events` | Many ordered audit events per shipment. Includes consent, proposal changes, write attempts, checks and handoffs. |
| `actions` | One row per unique `(shipment, kind, revision)`. Its ID is the outbound `Idempotency-Key`. Stores the fixed payload, send count and state. |
| `physical_outcomes` | At most one final scan per shipment, with optional cost in paise. Unknown cost stays null. |
| `feed_inbox`, `feed_cursor` | [Intake](rescue/intake.py) stores deduplicated notices, processing progress and the next page per credential namespace. |
| `api_budgets`, `model_allowance` | The first stores per-tenant request timestamps and cooldown. The second tracks attempts for the optional budgeted model adapter. |

## One booking through a lost reply

1. **Propose.** A morning request followed by an evening correction creates a new recap. Validate the latest date and slot in IST, from today through day three, excluding Sundays and expired windows. Flag repeated failures and apply any brand approval requirement.
2. **Authorise.** A clear yes must refer to the current recap. A conditional answer cannot book. The shipment lock serialises customer turns, staff actions and recovery. PostgreSQL holds an advisory lock on a separate connection across action commits.
3. **Persist.** Commit consent, revision, key and payload before sending. Mark a dispatch as sending before network I/O. Recheck cutoffs after waiting for capacity.
4. **Verify.** A complete matching first response is sufficient. After a timeout, server error or interrupted dispatch, read the shipment first. If the change is present, finish. If absent and safe to retry, reuse the key and payload. A retry requires fresh verification because the sandbox can replay stale data. Limit writes to three sends. Escalate conflicting or unverifiable results.
5. **Report.** The timeline records the decision. Repeated confirmation reuses the verified outcome. Only an independent delivery scan counts as a rescue.

## Design trade-offs

- **Webhooks and polling.** A webhook gives prompt notice. A durable polling cursor fills gaps. The sandbox caps pages at 50 records, so a 2,000-row sweep costs at least 40 requests. A rolling budget allows 30 starts per minute per key. Background reads stop at 20 and yield to pending writes. A 429 pauses the key according to `Retry-After`.
- **Bounded AI.** [Local masking](rescue/redaction.py) and local address parsing reduce disclosure. [Structured predictions](rescue/intent.py) assist interpretation. Code checks consent, allowed actions and dates. Templates supply replies. Ambiguous language can require staff review. The current strict automatic-return check still fails, so staff use the unconfirmed returns queue. STOP cancels reminders and suppresses replies, including staff messages.
- **Synchronous customer turns.** Waiting makes the returned result observable to the evaluator but exposes carrier latency to the caller. A future external worker would need a durable completion signal before replying.
- **Small deployment.** A single service and database simplify deployment. SQLite is for single-process development. The pilot has one host, a shared staff credential and a stable-key assumption. Broader rollout needs individual staff identity, explicit tenant and recurring-episode mapping, tested recovery and a trusted final-scan feed.

See [detailed design and scaling options](docs/architecture.md), [sandbox evidence](docs/sandbox.md), [verification history](docs/verification.md) and the [operations runbook](docs/operations.md).