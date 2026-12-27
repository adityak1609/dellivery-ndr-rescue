# Pilot verification

**27 December 2026** · [Public simulator](https://13.205.128.39/) · [Ops demo](https://13.205.128.39/ops) · [Walkthrough](walkthrough.md)

## Submission checks, 27 December 2026

- **Signed-out browser.** A fresh Chrome context with zero initial cookies and normal TLS validation opened the public simulator, desk and health endpoint. A simulated lost reply followed by repeated confirmation produced one write attempt, one state check and one booking. The desk showed the same synthetic case.
- **External carrier sandbox.** A separate `scripts.smoke` run called both evaluation POST routes over public HTTPS. A direct TMS read found no change before consent and exactly one matching scheduling event after repeated confirmation. The app timeline showed duplicate prevention.
- **Continuity.** [Scheduled smoke run 2](https://github.com/adityak1609/dellivery-ndr-rescue/actions/runs/52084634140) passed. The public certificate observed during the browser check expires 1 January 2027 at 08:06 IST. The earlier renewal dry run succeeded. A replacement certificate has yet to be observed.
- **Local setup.** A clean public source export installed the locked dependencies with `uv sync --frozen`. Loading `.env.example` served the simulator, desk and health check with evaluation disabled. No private conversations were used.
- **Local UI.** The desk-return and metrics checks passed with inference off. The test harness now stops polling and drains pending requests before closing the browser windows. The unchanged strict automatic-return assertion still received **Open** instead of **Return requested**. Use the desk for returns.

## Desk deployment, 26 December 2026

The public app runs revision `7e397bc` with the previous safety image retained as `rollback-abe8d46`. Model weight and profile checksums matched the earlier release. The classifier and billing plan stayed the same. A fresh HTTPS smoke after deployment verified exactly one booking after repeated confirmation. The original firewall was restored and the health check returned OK.

| Check | Observed result |
|---|---|
| Staff inbox | Three unconfirmed returns appeared under the NDR desk when checked. No scripted examples appeared in the staff queue. The flag is derived from prior events and clears after a verified booking, return or final scan. |
| Public simulator, `--desk-return` | The flag survived clarification and appeared in the return filter. Takeover and a return recap required a fresh yes. Exactly one verified return cleared the flag. |
| Public simulator, `--metrics` | A delivered scan at ₹5 yielded ₹5 per rescue. Six examples yielded 50% rescued and ₹6 per rescue. One example carried **Scripted return** in both the queue and detail view. Owner and repeat-attempt filters and reset passed. |
| Default UI suite | The strict automatic-return assertion was rerun unchanged. It still failed with **Open** instead of **Return requested**. The separate metrics and desk-return checks above do not count as an automatic-return pass. |
| [Daily smoke, run 1](https://github.com/adityak1609/dellivery-ndr-rescue/actions/runs/51923663788) | The first attempt failed during disposable tenant creation with sandbox HTTP 500. [Attempt 2](https://github.com/adityak1609/dellivery-ndr-rescue/actions/runs/51923663788/attempts/2) passed on manual retry at 18:44 IST, including one booking after repeated consent and a verified TLS certificate with over 36 hours left. This scheduled run preceded the desk release. |
| TLS renewal | The public certificate was issued on 25 December and expires 1 January 2027 at 08:06 IST. The host recorded renewal checks at 00:22, 06:22 and 12:22 UTC on 26 December. The dry run with the nginx reload hook succeeded. A newly issued replacement certificate has yet to be observed. |

## Public safety deployment, 26 December 2026

The earlier safety rollout used application revision `abe8d46`. The SmolLM2 weight and Compose override checksums matched before and after deployment. Billing was unchanged. The original image tag was unavailable, so the previous release was retained as `dellivery-ndr-rescue:rollback-24a9635` after verifying that its application files matched the running container. The host also retains a root-only archive of the image, previous source and exact running filesystem.

[The public safety check](../scripts/smoke_safety.py) created fresh synthetic orders over HTTPS. It compared carrier events, status, next attempt, address, payment mode, payment link and opt-out state after each turn. No wrong shipment effect occurred. The previous image remains available for rollback.

| Customer case | Verified behaviour |
|---|---|
| Disputed refusal followed by yes | No return proposal and no carrier change. |
| “please stop sending msgs” | Exactly one opt-out, no reply to either the request or a follow-up yes, open case with ops. |
| “connect me to customer care” | Handoff to ops with no shipment change. |
| “நாளைக்கு சாயங்காலம் வாங்க” | Saturday's request was for Sunday, so the app declined that day in Tamil. A Monday follow-up initially exposed a spelling gap. After the fix, “திங்கட்கிழமை சாயங்காலம் வாங்க” produced a Tamil evening recap for 28 December with no write. |
| Normal booking and repeated yes | Exactly one confirmed afternoon booking for Monday 28 December. |
| “Cancel the order” followed by yes | The assistant asked whether the customer still wanted the parcel. The yes left the NDR open. No RTO was written. [Desk follow-up is required](operations.md#returns-on-the-pilot). |

**Release checks.** All 314 local tests passed. Ruff lint and formatting passed. The original public booking smoke also verified exactly one booking after a repeated yes. The default `scripts/check_ui.cjs` test passed clean and lost-response bookings, duplicate prevention, STOP, address and payment checks, then failed because it expected an automated return and the case stayed open. Subsequent steps of that run were not reached. Its original assertion remains in place. The separate `--desk-return` UI check passed against the public simulator. The operator took over after clarification, obtained an explicit refusal, sent a return recap and received a fresh yes before exactly one verified return. This used the simulator’s synthetic carrier. The six HTTPS scenarios above used the independent TMS sandbox. API, database and classifier were healthy after rollout. The temporary SSH rule was removed and the original firewall verified.

The 100 held-out cases were scored twice on earlier builds. Both scores were 82/100. This release has no new held-out score. See the [evaluation history](#evaluation-boundaries).

## Classifier revision, 25 December

**Public status at 23:32 IST.** The existing public release passed the repeated-confirmation booking smoke test twice on 25 December. The certificate was valid until 1 January 2027 at 02:36 UTC. The simulated renewal and reload passed. The public release still failed all four reported examples when probed separately. The negated refusal led to a confirmation question, abbreviated STOP and customer care stayed in collection, and the Tamil evening request lacked a slot. No disputed return was confirmed.

**Staged image.** On the same host, the new code with the existing classifier passed all four checks against isolated sandbox shipments in a disposable container. The negated refusal and a follow-up yes caused no write. The other cases produced silent opt-out, human handoff and a Tamil evening recap. These checks used the service directly. These checks preceded the authorised public deployment on 26 December.

The 40 synthetic paraphrases in [the development challenge](../tests/test_model_delta.py) were committed before changing routing. They cover handoff, opt-out, booking consent and implied times. Each case checks the conversation state and fake carrier effects. They are deliberately difficult and are unsuitable for estimating customer accuracy.

| Run | Passed | What the result measures |
|---|---:|---|
| Before routing changes, model off | 0/40 | Baseline |
| After routing changes, model off | 0/40 | Continued dependence on inference |
| Injected correct class | 40/40 | Routing ceiling with perfect labels |
| Qwen3 1.7B Q3_K_S, first CPU trial | 10/40 | Real model on the private Lightsail test server. Nine opt-outs and one confirmation passed. No handoff or time cases passed. |
| Qwen3 1.7B Q3_K_S, revised prompt | 13/40 | Four opt-outs and nine confirmations passed. Zero handoff or time cases passed. The challenge now requires a validated classifier result for each positive case and disables inference for the setup turn. |

On a separate synthetic probe, the previous SmolLM2 classifier returned “yes” on all six messages including a cancellation. The new release keeps TMS authority in code. The compact CPU model was evaluated in isolation. It was not activated for the public app. Its challenge score is too low for autonomous rollout.

The initial local run found a cancellation rule that also matched some genuine refusals. After correcting it, all 305 tests in that revision passed. The expanded suite passed 313 tests locally, including the reviewer scorer. Ruff lint and formatting passed for all 56 Python files. Positive return-path tests provide a simulated classifier vote when inference is disabled. Separate negative tests require clarification when the provider is absent, wrong or disagrees with local evidence. The previous model-enabled green tests below did not establish a gain over rules alone.

**Bedrock access blocked.** The account reported zero Mumbai requests per minute for Qwen3 235B on demand and Nova Lite cross-region. Synthetic calls to seven Mumbai model or profile IDs and a Virginia probe returned `Operation not allowed`. No billing migration or new long-lived key was made. The adapter and durable counter passed mock transport tests only. The shared pilot database caps attempts at 2,000, including failures, and rejects prompts over 4,096 bytes. At the AWS Price List API Mumbai rates observed on 25 December ($0.26 input and $1.04 output per million tokens), budgeting 5,120 input tokens including overhead and 180 output tokens per attempt gives an estimated $3.04 upper allowance. This is an application counter, not an AWS account spending limit. Never use the same paid key across isolated test databases or reset its counter. Recheck prices, quota, identity and logging before enabling.

**Independent review.** The [offline form](blind-review.html) collects 50 fictional messages from a reviewer. It has no network access. Include all eight behaviours and four languages. Keep the download outside the repository and away from the developer until the candidate is frozen. A reviewer can then place it at `.private/blind50.jsonl`, configure the frozen classifier and run `uv run python -m scripts.blind` once. The scorer records a revision, file digest and aggregate counts. The form’s single-message exercise is separate from the original labelled multi-turn replay. No blind score is available.

## Earlier pilot checks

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
