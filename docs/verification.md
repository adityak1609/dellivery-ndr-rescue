# Rescheduling verification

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
| Visual review and held-out score | Unverified | Browser screenshots were unavailable. The 100 held-out conversations were intentionally excluded from development testing. |

See the [runbook](../README.md) for reproduction commands. The live write check establishes TMS scheduling. It cannot establish final delivery, prevented RTO or cost per rescue.
