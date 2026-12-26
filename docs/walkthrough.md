# Dellivery NDR Rescue walkthrough

## Start with the courier's risk

“A booking can reach the courier even when our system never gets the reply. Watch the write counter when I make that happen.”

1. Open the [simulator](https://13.205.128.39/). Point out the brand, masked shipment, recorded reason, repeat-attempt flag and STOP option. This is a synthetic order.
2. Pick an eligible weekday in IST. Change morning to evening before saying yes. The recap should change. The write count must stay at zero.
3. Confirm with response loss on. The timeline should show consent, a saved write key, one POST, an uncertain result and a shipment check that finds the evening slot. Repeat “yes”. The count must stay at one.
4. Show a clean booking on a fresh case. The first response already proves the result, so there is no extra read. Show STOP on another case. Messaging ends silently. The desk still owns the open failure.
5. Explain what the counters establish. They demonstrate a verified instruction. A courier delivery scan is required before we count a rescue.

## If the ops head says “Your bot booked the wrong slot”

> “I'm sorry. That could waste the customer's time and put the courier at risk of a penalty. I'll own this until we know the run is correct. I'll get the desk to take over this shipment now and ask dispatch to hold the disputed stop if they still can. We won't send a second booking while we investigate.”
>
> “I'll compare the customer's last confirmed date and slot in India time with the instruction we saved, the current transport record and the courier's run sheet. That will tell us where they diverged. If the change is already on the route, dispatch needs to handle it directly. We'll check for any other affected shipments and pause the affected automation if the fault is shared.”
>
> “If contact is permitted, the desk will apologise and confirm what the customer wants. We'll arrange a correction through dispatch, verify the result in the transport system and confirm it with the courier before we tell the customer it's fixed. I'll update you in 30 minutes with the scope, who owns each open case and our next check.”

**If pressed on prevention.** Reusing one write key protects against a duplicated instruction. It cannot fix a misunderstood date. Compare the recap revision and consent with the current TMS date and slot. If these match but the run sheet differs, escalate the sync issue. If the recap itself was wrong, investigate the input and language with the desk under approved privacy controls. Preserve the masked timeline. Never ask for a full customer record in a shared channel. Add the failure as a regression test and review the affected cohort before resuming. Route holds and corrections require dispatch coordination. The sandbox accepted a second reschedule with a new key. A new recap and customer yes are mandatory. Escalate conflicts to dispatch.

## Defend the scope

- **Start with scheduling.** Unreachable and deferred cases account for 1,027 of 2,000 client events. Of these, 521 are second failures. A repeat-attempt flag and brand approval option preserve coverage and make exceptions visible. [Breakdown by reason and attempt, with the repeat-attempt policy](review.md)
- **Treat denial separately.** Of 266 refusals, 130 were recorded as unrecognised orders. Check recognition once. A yes to recognition cannot approve return. [Courier remarks and the client’s guidance on unrecognised orders](review.md#reconciliation)
- **Prefer a safe handoff to guessing.** The TMS keeps address corrections, pending links and opt-outs open. Keep them on the desk's list. The corrected address still needs its own serviceability check even when the PIN has six digits. [Sandbox observations](sandbox.md#probe-results)
- **Show how the desk handles a return.** Say “Cancel the order”. In the live check the bot asked whether the customer still wanted the parcel. Saying yes left the shipment open. For a real refusal, take over, verify the request and propose a return. Only a fresh yes to that return recap authorises cancellation.
- **Put the safety boundary in code.** A customer who says “I never said I don’t want it” is disputing the courier’s note. Asking for a return confirmation could turn a hasty yes into a cancellation. The agent can suggest a return only when both the local rules and the classifier identify a refusal. An outage or disagreement means asking what the customer wants. Even after agreement, a separate yes is required. For “tomorrow after work,” a suggested evening slot is a question. The customer can correct it before we book. Escalate uncertainty. Voice can wait until recovery and consent have passed end-to-end checks.
- **Spend requests on customers.** A full sandbox scan takes 40 pages before retries against 30 requests per key per minute. Use webhooks for speed and polling for gaps. A stale replay in the sandbox is why we read the shipment on retries. [Sandbox observations](sandbox.md)

## Week one of a rollout

**Before launch**, agree with ops on the eligible shipment denominator, exclusions, baseline, delivery scan source and observation window. Start with a small set of brands and staffed hours. Randomly assign eligible shipments within brand, reason and attempt to chat or usual care where possible. Keep assignment stable across duplicate events. If randomisation is unavailable, report a matched comparison and its limitations.

| Review | Measure and decision |
|---|---|
| Every shift | Count wrong slots, duplicate instructions, changes without consent, post-STOP sends, privacy breaches and false success claims. Investigate any incident immediately and pause the affected path. Sample recaps across all four languages. |
| Daily outreach | Unique eligible shipments with an opener within 30 minutes of failed attempt ÷ eligible shipments. Show feed lag, missed webhooks recovered by polling, delivery receipts, replies and exclusions separately. The phone team's ~35% reach is context, not a comparable send rate. |
| Daily desk load | Count unique verified bookings and confirmed returns separately. Measure median and p90 from failed attempt to first verified decision, plus age of unresolved cases. Show pending payments, saved addresses, suppressed cases and uncertain writes by owner. Watch rate-limit waits and oldest unassigned work. |
| As scans mature | Delivered on next attempt ÷ completed next attempts. Delivered after NDR ÷ eligible NDR shipments for mature cohorts. Track final returns ÷ all shipments on the agreed pilot-brand baseline. Show pending outcomes and sample sizes by arm. Never infer a delivery from a booking. |
| Finance review | Divide actual chat, compute, infrastructure, desk time and incremental delivery spend by distinct post-NDR deliveries in the same cohort. Show unavailable when outcomes or costs are missing. Explain costs above ₹10. Estimate avoided returns separately using the difference from usual care. Each avoided return represents ₹150–200 of gross freight exposure. |

**Decision at day seven.** Expand only if the safety review is clear and desk capacity and contact latency are sustainable. Report immature cohorts separately. The client's four-week targets are RTO below 24% from 31%, next-attempt success above 70% and median resolution under two hours. A week of chat starts cannot establish these results. [Client targets and measurement definitions](discovery.md#measurement)
