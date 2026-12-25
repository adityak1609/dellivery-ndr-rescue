# Pilot verification

**25 December 2026** · [Public simulator](https://13.205.128.39/) · [Ops demo](https://13.205.128.39/ops) · [Walkthrough](walkthrough.md)

## Release checks

| Check | Observed result |
|---|---|
| Local regression suite | 228 passed including the demo-seeding regression. Ruff lint passed and 48 Python files met the formatter. SQLite with isolated test databases and a synthetic TMS. |
| Safety | 92 checks passed for return consent, STOP, contact preferences, date changes, closed slots and expiry while waiting. The canary test checked the captured model request, timeline and logs. |
| Real model | SmolLM2 135M Instruct Q4_K_M through local llama.cpp. All 35 adversarial cases passed three times. Each run had 71 application turns and 62 model calls with zero fallbacks. The p95 times were 1,055 ms, 956 ms and 873 ms. These are local application times with simulated transport, excluding public network latency. |
| Slower model trial | The first Qwen trial passed the same 35 cases with 24 fallbacks in 62 calls and an 8,063 ms p95. The benchmark rejected this run. A model returned an incorrect slot and consent on a simple probe. The model cannot authorise a write. |
| Hosted inference | Two public demo turns with the model enabled completed in 2.46 and 2.48 seconds with validated token usage. These two observations are not a latency percentile. The local benchmark above used a different machine. With only the model container stopped, the live demo logged two fallbacks and completed a verified booking. All three services returned to healthy state. |
| Public HTTP and carrier | `scripts.smoke` and `scripts.smoke_actions` verified a booking, repeated consent, PIN check, corrected address, payment link pending, return and silent STOP against isolated sandbox shipments. A 500 on the independent pre-confirmation read recovered. |
| Lost response | `scripts.lost_response` ran in-process using a real sandbox write. Discarding a successful response led to a state read and zero repeat POSTs. Simulated failures also covered 429, stale state, conflicts, failed changes and crash recovery. |
| Public restart | After a full host reboot the same pending recap and conversation ID were available. Consent followed by a changed slot and fresh consent produced exactly two TMS events, including repeated yeses. |
| Webhook | Registration returned 200. The sandbox created a synthetic NDR with 201. The authenticated desk reported the webhook as the source. The intake worker verifies carrier data before opening a case. |
| Public UI | The jsdom interaction script passed against HTTPS for the simulator, takeover, typed reply, operator recap, customer confirmation, scan, cost and filters. Anonymous staff requests returned 403 and protected access returned 200. Hindi and Tamil script replies passed live simulator checks. A later model-enabled UI pass timed out seeding the six examples. The seeding fix avoids five model calls for those fixed transcripts. The full public UI script passed after the fix. Interactive chats still use the configured provider. Native-speaker review and visual browser review remain open. |
| Continuity | Docker, PostgreSQL, nginx and cron recovered on boot. TLS renewal simulation passed. The database dump could be listed by pg_restore. A complete disaster recovery drill remains outstanding. |

## Evaluation boundaries

The fixed data split uses 200 development cases and 100 held-out cases. Replay verifies HTTP behaviour and fake transport effects against a Monday IST clock. It does not score delivery completion or independently measure every sentence's quality. A wrong effect means an applied fake write with the wrong endpoint, an extra write, an incorrect booking date or slot, or mismatched address fields. Missing actions and reply mismatches can fail a case without any incorrect write.

| Partition | Label matches | Silent STOP policy overrides | Other mismatches | Wrong effects |
|---|---:|---:|---:|---:|
| Development, rules path, revision `d1baa00` | 186/200 | 14 | 0 | 0 |
| Held-out first use, 23 December, revision `04f137f` | 82/100 | 1 | 17 | Unmeasured |
| Held-out **second and final use**, rules path, revision `fe408cd` | 82/100 | 0 | 18 | 0 |

The development replay also passed with the Qwen provider enabled and fallback available. The 186 direct matches include 64 bookings, 36 addresses, 20 prepaid switches, 17 returns, 14 silent-customer cases, 13 polite closes, 11 redirects and 11 requests for unsupported promises. The 14 opt-out labels call for an acknowledgement. The agreed silent policy prevents that message.

The final held-out command returned **exit code 1**. Only aggregate results were examined. No case-level diagnosis or tuning followed. The separate 50 unseen labelled conversations have not been supplied. Their first score, the 90% target and any further channel bonus remain pending. Keep this a supervised sandbox pilot.

## Economics

The demo records two final scans, one delivered and one returned. At an assumed ₹3 total cost per case, ₹6 spent across one successful delivery gives **₹6 per observed rescue**. This is synthetic, with no measured staff, model, hosting, channel or courier costs. The public server’s plan is US$12 per month before tax and overages. Allocate its actual invoice in rupees to the same cohort and include other measured expenses before comparing against the ₹10 finance threshold. Physical scans and actual spend are required to estimate real cost or RTO reduction.
