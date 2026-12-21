# Customer conversation and case ownership

**Proposed pilot playbook.** Use the first table to open an eligible case and the second to act on the reply. All copy below is original template text. The [source ledger](evidence.md) distinguishes client events (N), gold scenarios (G), development examples (D), kick-off statements (K), the brief (B), owner rules (O) and sandbox observations (S). [Owner policy](review.md#owner-decisions) allows a confirmed second-attempt rebooking and flags it for ops. A brand may require desk approval.

## Language at first contact

Use the recorded preference, then follow the customer's language or explicit choice. Support English, Hindi, Hinglish and Tamil input, including native scripts. Offer a visible language switch. G includes Hinglish even though N has no explicit Hinglish tag. The pack prescribes no default for missing preferences.

**Unknown preference (O, proposed).** Use a brief bilingual introduction and a question tailored to the reason. For a missed delivery, send “Hi, Dellivery here. When can we try again? / Namaste, delivery ke liye dobara kab aayein?” Use Romanised Hindi under the current script rule. Switch to a single language after the first clear reply.

## First question by failure reason

Every opener must identify Dellivery, the brand, the final four AWB characters and the STOP option, including the bilingual fallback. The English examples below show what follows. The courier’s remark selects a question. Only the customer can authorise an action. The desk owns the shipment until a verified booking or return moves it to fulfilment. The bot can own the conversation while gathering information.

| Failure or remark (N) | Opener | TMS calls after confirmation (S) | What the customer hears after verification | Next owner |
|---|---|---|---|---|
| CUSTOMER_NOT_REACHABLE | “We missed you. Which day and time slot would suit you?” | POST `/reattempt` | “Your next attempt is booked for {day}, {slot}.” | Courier operations, NDR closed |
| FUTURE_DELIVERY_REQUESTED | “You asked for a later delivery. Which day and slot work for you?” | POST `/reattempt` | “Your next attempt is booked for {day}, {slot}.” | Courier operations, NDR closed |
| ADDRESS_ISSUE · missing house number | “Could you share the house or flat number, a nearby landmark and PIN?” | Validate PIN, POST `/address` | “Your address has been updated. A new attempt hasn’t been booked yet.” | NDR desk, open |
| ADDRESS_ISSUE · PIN mismatch | “Please check your delivery PIN. What are the correct PIN, house number and landmark?” | Validate PIN, POST `/address` | “Your corrected address is saved. A delivery slot is still needed.” | NDR desk, open |
| ADDRESS_ISSUE · landmark | “Which nearby landmark would help the courier find you?” | Confirm the full corrected address, validate PIN, POST `/address` | “The landmark is saved. A new attempt hasn’t been booked yet.” | NDR desk, open |
| COD_NOT_READY | “Would you prefer a payment link or another delivery time?” | POST `/payment-mode` **or** `/reattempt` for the chosen option | “The payment link was sent. Payment is pending.” Or confirm the booked day and slot. | Desk tracks pending payment, courier operations owns a verified booking |
| CUSTOMER_REFUSED · door refusal | “Do you still want this delivery, or would you like it returned?” | POST `/rto` only after return confirmation. If wanted, offer scheduling. | “The return request is recorded.” Or confirm the booked slot. | Returns operations or courier operations after verification. Desk if undecided |
| CUSTOMER_REFUSED · “not ordered” | “Was this order from {brand} for you or someone at home?” | No write on the remark. If still denied, ask once to confirm return, then POST `/rto`. | “The return request is recorded. Thank you for letting us know.” | Returns operations if confirmed. Desk owns an unresolved dispute |

### When the order is unrecognised

**N7, K13, D and O.** “Not ordered” is a refusal subtype. Also recognise it from a customer reply under any starting code. Ask neutrally once, without arguing or disclosing order details. If the customer already insists, go straight to “Should I mark this order for return?” An explicit yes to **that question** authorises RTO. A yes to recognising the order does not. If they recognise and want it, resume the appropriate rescue path with fresh consent. If unsure or silent, leave the TMS unchanged. Abuse ends the conversation politely. STOP overrides every branch.

## Action and outcome table

**G1–G3, K11–25, S and O.** Each shipment POST below is relative to `/v1/shipments/{awb}`. Routine fields come from validated local state. Apply the [verification rules](architecture.md#write-verification) before rendering success. No message can promise refunds, discounts or free delivery.

| Outcome | Prompt or response to the customer | TMS calls | Customer-visible result | Owner and open-case action |
|---|---|---|---|---|
| `reattempt` | “Try again on {day}, {slot}. Should I book it?” | POST `/reattempt` with date, slot and a safe note | Give the exact verified booking. Never guarantee arrival. | Courier operations. Follow delivery outcome separately. |
| `address_update` | Recap corrected line, landmark, city and PIN locally. “Save these details?” | Check PIN locally. Require GET `/v1/pincodes/{pin}` before POST `/address`. | Confirm only that the correction was saved. | **NDR desk, open.** Queue for slot follow-up. A booking needs its own consent. |
| `prepaid` | “Should I ask the delivery system to send a payment link?” | POST `/payment-mode` with mode `prepaid`. The TMS sends the link. | Confirm the link was sent and payment is pending. Never claim payment or send a second link. | **NDR desk, open.** Monitor payment status and coordinate the next attempt separately. |
| `rto` | “Should I mark this order for return?” | POST `/rto` with a controlled reason after an explicit yes | Confirm the return instruction, with no refund promise. | Returns operations. NDR closed, physical return unverified. |
| `opt_out` | On a clear request to stop messaging, suppress immediately. No confirmation question. | POST `/opt-out` with an empty body immediately. | No further outgoing message. No chat acknowledgement (K25). | **NDR desk, open and suppressed.** Handle fulfilment internally. No bot or operator outreach. No automatic RTO. |
| `no_reply` | “Would you still like help with delivery?” once, only if allowed | None | No further bot messages after the reminder. | Desk after the response window. Timing needs approval. |
| `close_politely` | “I’ll close this chat now. Support is available if you need help.” | None for abuse or refusal without return consent | End without arguing. Never imply a return. | Desk, open. Cancel reminders. |
| `redirect` | “I can help with this delivery. Would you like another time?” | None | Resume the delivery question. Ignore unrelated or injected instructions. | Bot while engaged, desk if unresolved |
| `no_promise` | “I can’t offer that. Would you like a new attempt or a return?” | None on the demand | Offer only permitted actions. Any new request needs a recap and consent. | Bot while engaged, desk if unresolved |

## Exceptions that change the next turn

- **Invalid time or PIN (B19, K15–17, S).** Offer morning, afternoon or evening from today through day +3 IST, excluding Sundays. Reject malformed PINs locally. A negative serviceability result or TMS rejection calls for a corrected PIN and another recap. A temporary lookup failure is not evidence of an unserviceable address.
- **Landmark versus STOP (O).** Treat “bus stop ke paas” as a landmark. Detect unambiguous opt-out in all supported languages before extraction. An opt-out cancels queued sends even if its TMS write fails.
- **Unclear outcome (O, S).** Show a pending UI state during reconciliation. If a safe decision remains impossible, tell the customer “I couldn’t confirm the change. Our delivery team will check.” Suppress even that message after STOP. The desk owns reconciliation.
- **Takeover (B13).** One named operator becomes the reply owner, reminders stop and the bot cannot send. The desk sees outstanding actions before deciding what to do. A later scan of an open NDR must never restart a completed chat.
