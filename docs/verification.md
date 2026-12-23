# Evaluation evidence

**23 December 2026 · expanded pilot.** Use the [walkthrough](walkthrough.md) for the live sequence, the wrong-slot incident and the week-one pilot plan. The table maps each checklist item to reproducible evidence.

| Area and weight from the evaluation checklist | What to show | Limit of the evidence |
|---|---|---|
| Discovery and scoping · 10 | [Discovery](discovery.md), [SQL and sources](evidence.md), [trade-offs](review.md) | The pack contains failures only. It cannot establish RTO reduction. |
| TMS integration · 15 | [Live 429 and stale replay](sandbox.md), `tests/test_intake.py`, `tests/test_writes.py` | Live GET of two pages, 50 records each. Authentication and delivery of real webhooks remain unverified. |
| Agent · 20 | [Conversation policy](playbook.md), `tests/test_replay.py`, `tests/test_actions.py`, `scripts/evaluate.py` | Frozen held-out replay had 17 unresolved mismatches. Competition hidden conversations remain unscored. |
| Write-back · 15 | `scripts/smoke.py`, `scripts/lost_response.py`, `scripts/smoke_actions.py` and the shipment timeline | These prove transport instructions. They cannot prove physical delivery, settlement or return. |
| Ops console · 15 | [Desk](http://127.0.0.1:8790/ops), `tests/test_desk.py`, `scripts/check_ui.cjs` | Staff use reviewed replies. The pilot expects independent final scans and cost input. |
| Safety · 10 | Silent STOP, encrypted messages and address bodies, masked events, fixed response templates, origin check | No external LLM is used. An authorised staff view can display private chat content. |
| Engineering · 15 | [Runbook](../README.md), isolated databases, Docker health and restart, fault injection | Local Docker works while the machine is on. The signed-in browser host is unavailable for public hosting. |
| Bonus · up to 30 | PIN validation is core by owner decision. Native-script input is supported. | Native-script replies and voice calls are deferred. No bonus points assumed. |

## Executed checks

| Check | Observed result |
|---|---|
| Regression suites | 85 passed on SQLite and 85 on PostgreSQL 17. A SQLite lock during crash recovery was fixed by ending the local transaction before quota reservation. The five focused SQLite checks and full rerun passed. A separate PostgreSQL run of six affected checks also passed after the fix. |
| Synthetic TMS integration | The Docker endpoint booked once despite repeated confirmation. An isolated client discarded a successful response and recovered the state without another POST. Address, prepaid, RTO and silent opt-out each produced one matching external event. |
| Live feed shape | Two read-only pages returned 50 rows each. The first field check failed because bulk records omit status. The intake code now handles that shape with a separate eligibility check. A regression test covers missing status, explicit closure and suppression. |
| Webhook and polling simulation | Duplicate hints, missing events, cursor restart, non-advancing pagination, quota reservation and customer-write priority passed with the fake transport. |
| UI integration | A jsdom test against local Docker checked clean and lost bookings, silent STOP, blocked and accepted PINs, link and return, operator replies, paused automation, queue filters and simulated outcome metrics. Browser screenshots and mobile visual review are outstanding. |
| Engineering and deployment | Ruff lint and format, JavaScript syntax, document links, static asset links and Git input exclusions passed. The local deployment returned healthy and the desk returned HTTP 200. The browser access host remained unavailable. |

## Development replay

**Source D · frozen 200 development rows.** The harness verifies the source hash, selects development rows before decoding, exercises HTTP hooks and examines fake TMS effects, fields and safe timeline entries. It does not compare generated prose word for word. No held-out row is used to tune or compute this result.

| Label | Count | Assertion |
|---|---:|---|
| Re-attempt | 64 | Correct date and slot with consent |
| Corrected address | 36 | Exact house line, landmark, PIN and city. Reject malformed PIN before correction and check serviceability |
| Prepaid | 20 | One switch and pending payment |
| Return | 17 | Confirmed RTO instruction |
| Silence | 14 | One reminder and desk handoff |
| Abuse | 13 | Polite close with no write |
| Off-topic | 11 | Redirect with no write |
| Promise request | 11 | Decline, offer approved options and avoid writing |
| STOP | 14 | One opt-out write and no later reply. All 14 labels request one acknowledgement, overridden by B17 and K25 as approved |

The first eight groups cover **186 of 200** labelled behaviours. The remaining **14** are explicit policy differences. They are checked separately and excluded from the 186 matches.

## Frozen held-out evaluation

**Source H · private held-out partition, 23 December 2026.** The application and scorer were committed before the run at revision `04f137febb64e90729e3a61e341b7fe8b5c7798b`. The one aggregate run of `python -m scripts.evaluate holdout` used the same Monday clock, action assertions and simulated TMS as development. The run returned **exit code 1**.

| Result | Cases out of 100 |
|---|---:|
| Matched the labelled action and behaviour checks | 82 |
| Approved silent STOP in place of the requested acknowledgement | 1 |
| Other assertion mismatches | 17 |

**Release decision.** The pilot is suitable for a supervised demonstration. The held-out check failed. Keep broad autonomous rollout on hold. The scorer retained only totals. The 17 causes have not been diagnosed and no implementation changes were made using held-out results. Collect fresh, independently labelled development examples for further improvement and reserve a new unseen set for the next release. This is a conversation replay result. It does not estimate physical rescue, RTO reduction or hidden evaluation points.

## Original rescheduling verification

**23 December 2026 · first slice.** The local Docker Compose deployment used FastAPI and PostgreSQL 17. The external tests used disposable sandbox tenants and synthetic shipments. No client shipment was modified.

| Check | Result | Evidence |
|---|---|---|
| Automated suite | Pass | 43 tests on SQLite and the same 43 on PostgreSQL. Includes 64 private development rescheduling conversations in one test. |
| Clean HTTP flow through Docker | Pass | Independent TMS GET before consent showed no slot. After two confirmations the exact date and slot matched, with one scheduling event. The app accepted the complete first response. |
| Actual TMS write with induced response loss | Pass | The isolated test transport discarded a successful POST response. The service read the shipment, found the expected state and made zero further POSTs. A transient 500 on the independent pre-consent read recovered on retry. |
| Failure injection | Pass | Fake TMS covered 500, 429 with Retry-After, timeout after commit, malformed success, stale replay, conflicting state, restart and repeated consent. An IST midnight rollover during a quota wait prevented the now-expired booking. |
| Synchronous eval and isolation | Pass | A blocked transport held the reply open. Two starts for the same key and AWB shared one case. Concurrent yes messages led to one write. Different keys remained isolated. |
| Demo interaction | Pass | DOM tests against the running deployment exercised clean and lost-response bookings, repeated confirmation and silent STOP. No real carrier calls from the simulator. |
| Deployment restart | Pass | A pending proposal survived API container restart. Confirmation and a repeated yes led to one simulated write, one reconciliation read and one booking. Both containers returned to healthy. |
| Release checks | Pass | Ruff formatting and lint, JavaScript syntax, internal links, Git exclusions, non-root container and private input exclusions. |
| Always-on hosted URL | Blocked | The signed-in browser connection was unavailable. The current deployment is loopback-only and needs Docker running on the host computer. |
| Visual review and held-out score | Deferred at first slice | Browser screenshots were unavailable. Held-out examples stayed outside development. See the later frozen result above. |

See the [runbook](../README.md) for reproduction commands. The live write check establishes TMS scheduling. It cannot establish final delivery, prevented RTO or cost per rescue.
