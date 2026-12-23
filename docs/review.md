# Step 1 decision review

**Recommendation.** Start with a confirmed re-attempt, from NDR receipt to the operator timeline. This tests customer consent and the costliest failure mode for the courier. Scheduling is relevant to **1,027 of 2,000 client failures (51.35%, N2–N3)**. Of those, 506 are first attempts. The remaining 521 qualify for the approved second-attempt policy below.

[Discovery](discovery.md) · [Client SQL and sample breakdown](evidence.md) · [Conversation and ownership tables](playbook.md) · [Sandbox results](sandbox.md) · [Architecture](architecture.md)

**Source key.** B = client brief, K = kick-off transcript, N = client event SQL, G = labelled sample metadata, D = development examples, S = observed sandbox, O = owner rules. B and K numbers are file lines. The transcript contains no timestamps. Owner decisions below supersede the original discovery proposals.

## Owner decisions

| Decision | Evidence | Approved policy |
|---|---|---|
| Failed second attempt | B7 describes first failures. B10 asks to reach every NDR. N3 has 1,015 second failures, 50.75% of client events. Neither the call nor the brief sets a maximum. | After an explicit yes, allow booking and flag in ops. Per-brand desk approval is optional. D has 200 examples with no approval requirement or attempt field. All 64 rescheduling gold labels specify only action, day offset and slot. |
| PIN serviceability | K15–17 requires the lookup before an address write. The original scope deferred serviceability. S rejected a well-formed but unsupported PIN. | Core requirement. Check before any address write. On an unsupported PIN, ask again or escalate without writing. |
| STOP consent and acknowledgement | B17 and K25 prohibit further messages and K25 requires the opt-out call. O requires a yes before writing. G has 15 opt-outs and D expects one acknowledgement. | Follow K25. STOP authorises opt-out immediately. Cancel reminders, keep the case open with ops and send no message, including no confirmation. This intentionally overrides the sample acknowledgement. |

## Reconciliation

| Issue | What the sources say | Implication for the pilot |
|---|---|---|
| First failures and final returns | B7 estimates 18% first-attempt failure. B22 cites 31% RTO on pilot brands. N contains only failed shipments. | Different cohorts and outcomes may explain the gap. Confirm the baseline denominator, delivery feed and maturity window before comparing rates. |
| Contact versus reach | B7 quotes about 35% reached by phone. B10 asks for every customer within 30 minutes. K23 permits one reminder. G1 includes 21 silent conversations. | Report on-time outreach, delivered messages and two-way contact separately. Ask the client which event satisfies “reach”. Silence transfers to the desk after one reminder. |
| “Not ordered” versus refusal | K13 calls for a return if the customer insists. N7 places 130 order denials and 136 door refusals under the same code. G2 has 26 returns, 11 promise requests and 8 polite closes from 45 refusal examples. | Clarify recognition without pressure. A reply recognising the order cannot authorise a return. Confirm the specific return once. Never trigger RTO from a courier note or abuse. |
| Address detail | K15 needs a house number, landmark and PIN. N5–N7 show 176 PIN mismatches despite every address passing the shape check. All 11 PIN rejections in G1 involve five digits. | Parse locally, check syntax and collect missing details. Test a valid but unsupported PIN independently. The desk still owns a corrected address until the next action is agreed. |
| Language | K11 describes regional preferences and native-script input. N4 has 613 unset preferences and no Hinglish tag. G3 includes 88 Hinglish samples without regional denominators. | Avoid inferring language from region. Use the [bilingual fallback](playbook.md#language-at-first-contact) and switch on reply. Accept scripts as input. Native-script output remains a bonus under O. |
| Payment and promises | K19 says the TMS sends the link. S shows `PREPAID_PENDING` and an open NDR. B18 also prohibits free-delivery promises. | Confirm link initiation only. Keep the desk responsible for pending payment. Never promise refunds, discounts or free delivery. |
| Calendar | B19 excludes Sunday. N and S comparison B2 found 401 historical Sunday failures in the pack and 394 in the sandbox. | Historical failures do not grant permission to schedule on Sunday. Use the current IST calendar for every new booking (O). |
| Webhook and retry advice | K5–9 reports webhook drops and advises retries with idempotency. S reproduced transient 500s and one effect for each tested same-key replay, but one replay returned stale status. | Poll to reconcile missing events. Save the key before sending. Accept complete clean first responses. Check current shipment state on ambiguity or replay. |
| Host and credentials | K31 refers to sandbox keys on the docs page. The README line 8 hostname failed DNS. S found tenant creation instructions at the owner-supplied host. | Use the working host only. Create isolated test credentials and bind supplied eval credentials to their conversations. No credentials belong in the repository. |
| Closed versus rescued | K27 wants a rescued count and cost. S closes booked re-attempts and confirmed returns. Neither establishes physical delivery. | Keep verified actions, open work, RTO instructions, completed returns and delivered rescues separate. Report final-outcome metrics as unavailable until the outcome feed exists. |

## Economics and outstanding operating details

**Finance (K27, B7).** ₹10 per rescue is a threshold for explaining cost to finance. Freight exposure is ₹150–200 per return. Include model calls, channel, infrastructure, desk time and incremental delivery expense in the cost definition. Mark unknown components and denominators explicitly. The sandbox and pack supply no actual rescue cost.

**Proposed comparison.** Match mature pilot and usual-care cohorts by brand, reason and attempt. Multiply the difference in RTO rates (usual care minus pilot) by eligible pilot shipments to estimate incremental returns avoided. Multiply positive avoided returns by the brief's freight range to estimate gross freight savings. Report incremental cost per avoided return only when the estimated reduction is positive. Keep this separate from spend per observed post-NDR delivery.

**Confirm with operations.** Agree on reminder delay, quiet hours, return cut-off, desk escalation timing, the source of payment and delivery status, the event that counts as contact and how pre-existing opt-outs reach the system. The clock definitions in [discovery](discovery.md#measurement) are proposed.

**Build scope.** First slice approved for rescheduling, eval hooks, verified write-back, shipment timeline, tests and deployment. See [the implementation guide](../README.md) for the current scope.
