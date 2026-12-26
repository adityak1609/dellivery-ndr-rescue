# Pilot operations

## Run the desk

Use [the simulator and desk](../README.md#run-the-demo) with synthetic data. The demo keeps a browser-specific workspace capability in local storage. Case identifiers are opaque. Anyone with the relevant capability can use that view. Do not put real information in simulated orders.

For an isolated live pilot, configure a persistent `RESCUE_SECRET`, Postgres, the trusted `TMS_BASE_URL` and a high-entropy `OPS_TOKEN` in the host's secret store. Use `/ops?live` to sign in. The staff token stays in page memory. A random operator session in tab storage binds a claim. The pilot token grants access across all configured brands. Limit this deployment to trusted staff behind TLS and a restricted network. This token is unsuitable for sharing across independent businesses. Disable eval hooks on a production host. Do not log headers, request bodies, capability URLs or payment links.

A desk agent can read encrypted conversation content through the authorised case view. The diagnostic timeline contains safe event descriptions and the AWB suffix. Agent and customer messages are encrypted at rest in a separate table. A configured classifier receives the current sentence after local redaction plus structured shipment context. No past messages, customer profile or credentials are included. Keep the pilot synthetic. Free-form names and addresses are difficult to identify reliably across languages. Limit staff access to the desk and agree a transcript retention period and deletion process with the client before production use.

1. Search by brand or suffix and filter by owner, reason, language, attempt or state. Verify the shipment before acting. The live list refreshes every four seconds. The full list is filtered locally. Counters cover the whole workspace.
2. Select **Take over**. A shipment lock serialises claims, customer turns and writes. The next automated response and reminder are blocked. Choose a reviewed reply and read the preview in the conversation language. **Type reply** permits short staff messages. The server blocks common financial promises and booking claims. This filter is incomplete across languages, so review each message. **Propose action** sends a booking or return recap and hands control to the confirmation flow. **Resume assistant** discards stale consent. STOP blocks even staff replies.
3. **Return to desk** releases the case to other staff. A new clear request can resume an unclaimed case unless a write needs investigation. A lost browser session currently requires administrator intervention to clear an abandoned claim. Approval of a second-attempt booking is separate from claiming the chat. Review the consent and slot on the timeline before using **Approve booking**.
4. **Open customer view** opens the private chat. Treat the entire link as a credential. The customer can reply and view new replies or reminders. An approved channel for distributing private links is still required. Opening a web inbox is an outreach attempt. It does not establish that the customer read a message.
5. After a confirmed address correction, follow up on a slot. For a pending payment, wait for settlement evidence. For STOP, work internally without outreach. For a transport conflict, compare live TMS state and the dispatch sheet before any corrective action. Never use a fresh write key to force an uncertain change.

## Returns on the pilot

**The delivery desk owns return decisions.** On 26 December the live bot asked whether the customer still wanted the parcel after “Cancel the order”. The next “yes” answered that question. The shipment stayed open. The rule and classifier must agree before the agent can offer an automated return. Select **Unconfirmed returns** to see the outstanding reviews, including older cases with a recorded clarification. The count covers the whole workspace. The filter combines with owner, language, reason, status, search and repeat-attempt filters. Pending return recaps also appear here. These cases appear under **NDR desk**. The flag does not claim the case or pause automation. Use **Take over** to do that.

A clarification, takeover or STOP preserves the review flag. Never contact a suppressed customer. A verified booking, verified return or final carrier scan clears the review. The example generator explicitly marks its return **Scripted return**. Its outcome and cost illustrate the metrics and provide no evidence of live model accuracy.

1. Find the open shipment and take over. Review the latest request and stop if the customer opted out. A courier refusal note alone cannot authorise a return.
2. Clarify whether the customer wants delivery. A yes to “Do you still want the parcel?” keeps the order. Offer a booking if appropriate.
3. For a genuine refusal, propose the return from the desk. Obtain a fresh yes to the explicit cancellation and return recap. Verify the TMS outcome in the timeline before treating the case as returned. Escalate uncertain writes without issuing a second instruction.

## Rollback for the desk update

The prior safety release is tagged `dellivery-ndr-rescue:rollback-abe8d46`. The root-only directory `/opt/ndr-rollback-abe8d46` holds `image.tar` and `source.tar`. Keep the existing database, private environment and model weights. A rollback changes the running application only. A wrong carrier action also requires immediate shipment review with dispatch.

If a wrong action is detected, run these commands from the authorised host. If the rollback tag is missing, load it first with `sudo docker load -i /opt/ndr-rollback-abe8d46/image.tar`.

```sh
cd /opt/dellivery
sudo docker tag dellivery-ndr-rescue:rollback-abe8d46 dellivery-ndr-rescue:local
sudo tar -xf /opt/ndr-rollback-abe8d46/source.tar
sudo docker compose up -d --no-build --no-deps --force-recreate --wait --wait-timeout 120 api intent
sudo docker compose ps
curl -fsS https://13.205.128.39/healthz
```

The rollback retains the safety fixes but lacks the return review filter. Review the timeline manually for unconfirmed returns. Restrict use to supervised synthetic checks and resolve the incident before resuming the pilot.

## Notifications and polling

Set `FEED_TMS_KEY` only for a tenant approved for feed processing. This activates background polling for that tenant's open records. Supply `OPS_TOKEN` and use a stable secret. Keep both feed settings empty for eval-only testing. The supplied eval key stays attached to the canonical case. The feed never enumerates arbitrary eval credentials.

- The optional receiver uses an independent `FEED_WEBHOOK_TOKEN` as a bearer credential. POST `/api/webhooks/ndr` accepts an envelope shaped like `{"event":"ndr.created","data":{"awb":"…","ndr_id":"…"}}`. It durably saves encrypted identifiers and acknowledges with 202. It fetches trusted context from the configured TMS. The URL-only sandbox uses an additional route with a random path segment of at least 43 URL-safe characters. Keep this capability out of logs. The deployed sandbox callback was registered and verified with a synthetic NDR using `scripts/webhook.py`.
- Poll with `status=open` and `per_page=50`. Follow `next_page` to null and begin another sweep after a minute. The cursor advances only after records are enqueued. A crash can repeat a page. Inbox identity is the credential namespace and NDR ID. A shipment lock absorbs concurrent starts for the same AWB. Poll rows can omit status. Check each new shipment's live state before outreach.
- The feed may use at most 20 of 30 request starts in a rolling minute. Pending customer writes preempt feed reads. A 429 pauses the credential according to Retry-After. No pause is shared across unrelated keys. After five unsuccessful processing cycles, an item enters the database inbox's review state. Monitor counts grouped by state in `feed_inbox`. Pre-case errors still need an operator alert and redrive workflow.
- An initial 2,000-record historical backlog needs more than 100 minutes at this read budget, before retries. The 30-minute outreach target requires an agreed cutover cohort, a bulk suppression feed or more TMS capacity. Do not enable a full historical backfill for real customers without that agreement.
- The ten-second maintenance loop checks silence and interrupted dispatches. After 20 minutes without a response it appends one reminder. Another 40 minutes of silence hands off to the desk. These are configurable pilot assumptions. Confirm timing and quiet hours before live outreach. Replying, opting out or transferring ownership cancels the reminder. Evaluation turns synchronously complete their own writes.

## Brand controls

`BRAND_POLICIES` is a JSON object indexed by case-insensitive brand name. The following is a synthetic example.

```json
{
  "Northstar": {
    "tone": "warm",
    "actions": ["reattempt", "address", "rto"],
    "languages": ["en", "hi", "hinglish", "ta"]
  }
}
```

The default neutral greeting supports all four languages and all four actions, including `payment-mode`. Warm tone adds a local greeting. Unsupported preferences fall back to the first enabled language. An explicit unsupported language request goes to the desk. Missing preferences receive a short English and Hindi opener if both are allowed. Out-of-policy actions go to the desk. STOP always works. Use `DESK_APPROVAL_BRANDS` for second-attempt approval exceptions. Restart after changing environment settings.

## Outcome accounting

Use `POST /api/desk/{id}/outcome` after receiving independent physical evidence. Use the same staff headers as the desk and a body such as `{"outcome":"delivered","cost_paise":300}` for a synthetic illustration. The only final states are `delivered` and `rto`. The first result is immutable through this pilot endpoint. An identical retry is safe. A conflicting result returns 409. Supply all allocated costs in integer paise or omit the field if unknown. Do not enter zero for an unknown expense.

| Counter | Pilot definition |
|---|---|
| Contacted | Distinct cases with an opener recorded in web chat. Excludes blocked outreach. Delivery receipts and replies need separate reporting. |
| Resolved | Distinct contacted cases with a verified re-attempt booking or confirmed return. Address, link and STOP cases stay open with the desk. |
| Median resolution | Median time from a valid TMS attempt timestamp to first verified decision. Missing or negative durations are excluded. The timed count shows coverage. |
| Rescued | Post-NDR deliveries divided by cases with final outcomes. The console shows the denominator and pending count. This provisional measure can be biased while results are outstanding. Evaluate the full eligible cohort only after maturity. |
| Cost per rescue | All known costs for the same cases with final outcomes divided by delivered cases. Blank for incomplete cost coverage or zero deliveries. Include agent, channel, compute, staff and incremental delivery costs. |

## Release limits

The pilot runs on AWS with Docker Compose. Production notification delivery, the final scan feed, real costs, central identity, credential rotation, shared tenant mapping across rotated keys, repeated failure episodes for an existing AWB and production load remain open. A later failure on an already known AWB currently attaches to the existing case. It cannot independently authorise a new booking. Use the desk for these cases. Test language variants beyond the frozen development sample before expansion.

## Hosting and continuity

The Mumbai pilot uses a static IPv4 address. Only the web proxy accepts public application traffic. SSH access is restricted to the provisioning address. The app runs as an unprivileged container. Secrets stay in a root-only environment file on the host. The restricted model container shares only the API network namespace, with a read-only weight file and loopback listener. The Windows operator launcher reads a locally protected token, places it on the clipboard and opens the staff page. Avoid clipboard history or sync and use a trusted device.

The [daily public workflow](../.github/workflows/live-smoke.yml) requests a fresh synthetic sandbox booking and checks TLS on a schedule set for 07:47 IST through 31 January 2027. It also supports manual dispatch. Check Actions for failed or delayed jobs before the walkthrough. A certificate with less than 36 hours remaining fails the check. A scheduled job is not evidence that a future renewal or test passed.

The [bootstrap script](../scripts/serve_pilot.sh) installs the API, database, TLS renewal every six hours and a five-minute health check. Confirm the certificate and external health daily during the event. The host schedules a seven-day rotation of PostgreSQL dumps on the same disk. These backups cannot recover a lost host. Preserve an encrypted off-host backup and the application encryption key separately before retiring the instance. The [Lightsail plan](https://aws.amazon.com/lightsail/pricing/) renews until removed. Review on 1 February 2027. No automatic deletion is configured.
