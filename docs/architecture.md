# Architecture and rollout design

**A booking belongs to a shipment.** The chat captures an authorised change. The database decides whether that change still needs to be sent. A single verified result serves the customer, the ops timeline and the synchronous evaluation hook.

```mermaid
flowchart LR
    T[TMS] -->|ndr.created| A[FastAPI]
    W[Worker] -->|poll, write, reconcile| T
    C[Mobile web chat] <-->|messages and events| A
    O[Ops console] <-->|takeover and timeline| A
    E[Eval hooks] <-->|wait for final turn| A
    A <-->|transactions and results| P[(Postgres)]
    P <-->|durable jobs and events| W
    W <-->|masked intent only| L[Extractor]
```

**Current build.** FastAPI serves static HTML, CSS and JavaScript for the phone chat, simulator and desk. The small number of views, same-origin credentials and single Docker deployment favour this over a second Next.js runtime. PostgreSQL stores consent, immutable actions, private conversations, feed work and structured events. Customer requests directly await transport completion. In-process background loops handle reminders, recovery and optional feed intake. Local code validates intent. A model can classify the locally redacted current sentence with structured context. It can recognise opt-outs and handoffs, suggest a slot and support a bounded affirmative reply to a pending booking. Conditional agreement invalidates the recap. Automated return proposals require independent agreement between rules and classifier before asking for consent. It has no access to the transport client or raw chat history. The browser refreshes the desk every four seconds. See the [runbook](operations.md) and [current implementation](../README.md).

**Target design.** The diagram and sections below describe scaling beyond this deployment. A separate worker, distinct recurring NDR episodes, a distributed job queue, named staff identity and server-sent events are design options. They are outside the current release. Source tags refer to the [evidence ledger](evidence.md).

## Intake, language and ownership

- **Recover missed events (K5, S).** Accept authenticated webhooks into a durable inbox, then acknowledge. Reconcile through paginated polling, following `next_page` until null and periodically revisiting the beginning as records move. A unique `(tenant, ndr_id)` absorbs webhook and poll duplicates. Keep one active case per `(tenant, awb)`. A new failure adds history. A repeated open record cannot reset consent, suppression or desk ownership.
- **Watch the clock (B10).** Anchor the 30-minute outreach target to `attempted_at`, including ingestion delay. Prioritise new failures over backfill, and flag late ones. Use the feed for initial context and persist opt-outs across restarts. For ambiguous eligibility or unknown suppression, obtain current state before first outreach. An AWB-filtered NDR result alone cannot establish open status (S). Fresh intake checks are distinct from post-write verification.
- **Constrain the model (O).** Detect opt-out locally before extraction in all four languages. Distinguish a landmark such as “bus stop ke paas” from a stop request. Parse addresses locally. Remove names, phones, addresses and identifiers before any model call. If safe masking fails, use a fixed prompt to the customer or hand over. Treat messages and courier notes as untrusted data. The model returns a closed intent schema only. Code validates actions, dates, PINs and ownership. All replies use [per-language templates](playbook.md).
- **Control sends.** Persist a single owner and generation per shipment. Taking over increments the generation and cancels queued bot replies and reminders. A final send check under the same ownership guard prevents stale work. STOP immediately suppresses all outgoing messages, even on TMS failure. Route in-flight writes through reconciliation before further operator changes. Schedule at most one reminder per case and cancel on reply, handoff, closure or suppression (K23–25).

## One effect per authorised change

**Proposed Postgres invariants (O, motivated by S).** The API and human console use the same write path. Session IDs, message IDs and worker attempts cannot define independent shipment writes.

| Race | Protection | Observable outcome |
|---|---|---|
| Poll and webhook carry the same event | Unique inbox event and a shipment row lock | One case, one opener |
| Two chats open on the same AWB | Resolve a canonical tenant and AWB before opening. A partial unique index allows one active case. Attach authorised sessions to the same case, proposal and revision. | Both see the same pending change |
| Two identical proposals or repeated “yes” | Under the shipment lock, canonicalise action and validated parameters. Reuse the existing pending or applied intent for the same delivery episode. Atomically consume the current proposal revision once. | The second confirmation joins the existing job or reads its terminal result |
| A customer edits a proposal | Supersede the old revision. Require a fresh recap and explicit consent for the changed fields. Reject a stale or ambiguous yes. | No write for superseded details |
| Two workers, timeout or crash | A unique action row, one dispatch lease and a persisted first-attempt marker. A lost lease enters reconciliation before another dispatch. | Every retry uses the original persisted key and body |

**Transaction boundary.** Lock the shipment. Check the current owner, delivery episode, consent and proposal version. Persist an immutable action per `(tenant, awb, episode, canonical_intent, step)`, including an opaque idempotency key, encrypted payload, consent reference and outbox job. Commit **before** network I/O. A keyed digest of normalised parameters can index equivalent proposals without storing plaintext in keys. A new chat, duplicate event or new “yes” cannot mint a new episode. Only a genuine subsequent failure or a confirmed change after an intervening state transition permits a new intent. Serialise conflicting actions on the shipment. Never merge different tenants by AWB alone.

Before dispatch, revalidate the approved plan and calendar. For a multi-step confirmation, each step has its own key and verification result. On partial failure, preserve verified effects and pause dependent work. A worker crash after sending is an unknown outcome even if the local transaction has no response.

## Write verification

**Owner rule O, observed states S.** A complete first-try 2xx response for the correct AWB that proves the requested change is sufficient. **No follow-up GET on that path.** A missing field, mismatch, timeout, lost response, write 5xx or possible previous dispatch requires reconciliation.

| Action | Sufficient state in the clean first response or shipment read |
|---|---|
| Schedule | `REATTEMPT_SCHEDULED` with the exact requested `next_attempt.date` and `slot` |
| Address | Corrected line, landmark, city and PIN match after safe local normalisation |
| Prepaid | `PREPAID_PENDING` with payment link present. This proves initiation only |
| Return | `RTO_CONFIRMED` for the shipment |
| Opt-out | `opted_out=true` |

1. **Unclear write.** GET the shipment before any resend. Compare the intended fields and, where needed, the timeline with the known prior state. If applied, record success without resending. If the GET fails, retry the read with capped exponential backoff and jitter. If state conflicts or evidence is insufficient, hand off with the action locked.
2. **Clearly absent.** If still eligible, retry using the same saved key and immutable body. **After a retried write**, verify with a fresh shipment GET even for a matching 2xx. A replay returned stale status in the [sandbox experiment](sandbox.md#probe-results). Never rotate keys to bypass uncertainty.
3. **Definite rejection.** A 422 requests corrected fields and fresh consent. Isolate 401 or 404 failures for ops. For 429, suspend the credential until the advertised deadline. Retry a definitely rejected request only when allowed. Any uncertainty about an earlier attempt still requires a read first.
4. **Finish.** Persist the result, timeline entry, ownership change and allowed template together. An exhausted budget ends in manual review with no outstanding automatic writes and no success claim. Do not declare delivery, completed payment or a physical return from a booking, link or return instruction.

## Request budget

Share a rolling **30 requests per minute per key** across every caller (O, K5, S). Use an opaque credential fingerprint for rate accounting. Count reads, failures and retries. Honour `Retry-After` across workers, supporting delay seconds and HTTP dates. Customer writes and their checks outrank polling. Reserve capacity for interactive traffic. The [live 429 test](sandbox.md#rate-limit) confirmed that failures consume capacity in the observed burst.

**Capacity check (B10, S, N8).** The original 2,000-case scan needed 40 pages before retries. At most 900 requests fit in a 30-minute target window on one key. Reading every historical shipment individually at startup would exceed that budget. Confirm a bulk suppression and eligibility source for backfill. The client file's peak of 21 new failures per rolling half-hour is a separate workload. Measure ingestion lag and outbound latency separately.

## Synchronous evaluation with an asynchronous worker

Enable only with `ENABLE_EVAL_HOOKS=true`. Preserve the [exact JSON contracts](../AGENTS.md#exact-test-hooks).

1. `POST /api/eval/conversations` binds the supplied TMS key to that tenant and conversation, resolves the canonical shipment and returns its conversation ID and opening messages. Isolate credentials even when AWB strings coincide.
2. `POST /api/eval/conversations/{id}/messages` records the turn. The API awaits the durable result of **all actions for that turn**, including child writes, rate-limit waits, retries, reconciliation and reply creation. A repeated confirmation waits on the existing action. Commit before waiting so the worker can take the lock.
3. The worker signals completion after commit. Recheck persisted state on wake-up and periodically in case a notification was lost. Return the final `messages` only when the turn has no outstanding writes. An opted-out turn may return an empty list. Never return a queued acknowledgement, HTTP 202 or a provisional success. A later reminder is independently scheduled work.
4. Set service and proxy timeouts to cover the bounded retry budget. A disconnected caller cannot cancel or duplicate the committed action. Recover its result by turn and action reference.

## Product, privacy and proof

The chat offers editable recaps and a language switch. The live ops queue filters by brand, reason, language, attempt, age, status and owner. Show messages beside an ordered timeline of every receipt, consent, action, retry, reconciliation and takeover. Server-sent events resume from a persisted sequence. Separate TMS state, chat ownership, suppression and final delivery in the [metrics](discovery.md#measurement).

Encrypt private payloads and credentials. Authorise by tenant and role. Mask the desk view by default. Keep raw bodies, customer text, keys, identifiers, addresses and payment links out of logs, traces and error reports. Use an allowlist for diagnostic events.

**Acceptance tests after approval.** Assert a clean booking needs one POST and zero verification GETs. Inject a lost successful response and assert one POST followed by a confirming GET. Simulate failed writes, stale replays, 429s, worker restarts, repeated yes, two sessions for one AWB, two tenants with the same AWB, takeover and STOP. Assert one TMS effect per confirmed intent. Hold the fake TMS response open to prove the eval reply blocks. Deploy the tested scheduling slice early. Preserve the [frozen split](evidence.md) for later evaluation.
