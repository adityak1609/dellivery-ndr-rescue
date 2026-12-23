# Sandbox contract and experiments

**Source S · 21 December 2026.** All counts, codes, timings and state transitions on this page are observations from isolated tenants on the [owner-supplied TMS sandbox](https://d2fx6o52qv8n2b.cloudfront.net/). Its public root returned HTTP 200 and documented sandbox tenant creation. The different hostname in the pack README (line 8) failed DNS resolution with both Python and curl. No credentials went to that host. Results apply to the working host only.

## Rate limit

I created a separate disposable tenant and requested the empty closed-NDR list (`GET /v1/ndr?status=closed&per_page=1`). No shipment writes were needed.

| Phase | Observed result (S, server time in IST) |
|---|---|
| Initial reads | 30 attempts, comprising 27 HTTP 200 and 3 HTTP 500 responses |
| First blocked read | Request 31 at 13:07:44 returned HTTP **429** with `error.code=RATE_LIMITED`, `error.message` and **`Retry-After: 16`** |
| Recovery | Stopped traffic for that credential. The next read of the same route after 17.12 seconds returned HTTP **200** at 13:08:01 |

The observed header was a delay in seconds. Count failed calls against the local budget. One observation does not establish the reset algorithm. Never hard-code the observed delay. This deliberately crossed the test quota once at the owner's request. The production scheduler must stay within the limit.

## Probe results

I used five new synthetic AWBs with simulated customer consent. All original records were read-only. Each test key was saved before its request. Replays used the original key and body. I compared shipment state and timeline before and after replay.

| Action | Verified on shipment GET | Effect on global NDR list |
|---|---|---|
| Re-attempt | `REATTEMPT_SCHEDULED`, matching date and slot | Closed |
| Address | `ADDRESS_UPDATED`, all four fields matched, including landmark | Open |
| Switch to prepaid | `PREPAID_PENDING`, `PAYMENT_LINK_SENT`, link present | Open until a separate booking |
| RTO | `RTO_CONFIRMED` | Closed |
| Opt-out | `opted_out=true`, `CUSTOMER_OPTED_OUT` | Open |

**Replay experiment.** Each of the five actions left one timeline event for its tested intent after a same-key replay. A control re-attempt using the same body and a fresh key added another scheduling event. A replay of the earlier prepaid request *after* scheduling returned the old `NDR` status with HTTP 200. A new shipment GET still showed `REATTEMPT_SCHEDULED` and one payment event. A replay can serve stale state. Accept a complete matching first response. Verify retries and unclear results against the shipment as described in the [write protocol](architecture.md#write-verification).

**Retrieval.** `GET /v1/ndr` defaulted to the open count and 50 rows. Sizes 51, 100, 101 and 1,000 returned 50. Page and size zero together became 1 and 1. Page 40 was full with `next_page=null`. Page 41 was empty with the same terminator. Follow `next_page`. The original scan took 44 requests, including four retried 500s. A full sweep cannot fit inside a 30-request minute.

**Filtering.** An unknown status returned 200 with an empty list. An AWB lookup returned a closed shipment under `status=open` and an open opted-out shipment under `status=closed`. An unknown AWB returned an empty list. Use the AWB lookup for NDR context and the shipment endpoint for live state. Validate filters locally.

**Validation.** The sandbox accepted day +3 and rejected yesterday and day +4. A three-digit PIN produced HTTP 200 with `valid=false` on lookup. A well-formed test PIN returned `valid=true, serviceable=false` and produced a 422 on the address write. Syntax and serviceability are distinct.

| HTTP | Observed JSON envelope `{"error":{"code":"…","message":"…"}}` | Response policy |
|---|---|---|
| 401 | `UNAUTHORIZED` for missing auth | Pause that credential and alert ops |
| 404 | `NOT_FOUND` for both invalid route and unknown shipment, different messages | Check route and AWB, no blind retry |
| 422 | `BAD_DATE`, `BAD_SLOT`, `BAD_PINCODE`, `NOT_SERVICEABLE` | Ask for corrected details and fresh consent |
| 429 | `RATE_LIMITED` with `Retry-After` in the response headers | Block all traffic for this credential until the deadline. Give customer writes priority on release. |
| 500 | `INTERNAL` with “Upstream timeout” on reads, “Unexpected error” on nonnumeric page | Validate input first, bound retries, reconcile ambiguous writes |

## Limits of this evidence

**Follow-up on 23 December 2026 (S).** Two bulk pages of 50 records returned the next page numbers 2 and 3. All 100 records omitted the individual lookup's `status` field. The client accepts these rows on the open feed, then checks current shipment status and opt-out before outreach. The follow-up used a disposable sandbox tenant and displayed aggregate counts and field names only. See the [build verification](verification.md) for subsequent action and induced loss tests.

The GETs following clean writes above were controlled observations for discovery. The application will skip them on a complete first response. A lost write response did not occur naturally. Key expiry, simultaneous submissions, cross-key isolation, webhook delivery and signature format, payment completion, final delivery reporting and an in-window Sunday rejection remain unverified. The probe's eligible calendar window was Monday through Thursday. Test ambiguous outcomes and concurrency deterministically after approval.
