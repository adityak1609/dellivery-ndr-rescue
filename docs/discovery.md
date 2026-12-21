# Dellivery NDR Rescue

**Pilot decision draft · [Sources and SQL](evidence.md) · [Approved policies](review.md)**

## The operational problem

**Client brief (B7–13).** About 18% of COD shipments fail on the first attempt. A 40-person desk in Gurugram calls from a spreadsheet, reaching about 35% of customers, often after the courier has marked the shipment for return. Each return to origin (RTO) costs the brand ₹150–200 in freight.

Customers need a quick way to recognise an order, correct a delivery or decline it. Couriers need one accurate instruction in the transport management system (TMS). The desk needs to see unresolved work and take over. Brands need fewer returns and a defensible cost per rescue.

## Where to start

**Client events (N1–N4, N7).** Unreachable and deferred deliveries make up 1,027 of 2,000 failures (51.35%). Start with scheduling. Of those, 521 are second attempts. Flag these in ops. Require desk approval only for configured brands (O). A further 130 events record “not ordered” under refusal. Ask neutrally and confirm before any return.

## Pilot scope

- Combine webhook and polling events. Start a WhatsApp-style web chat in English, Hindi, Hinglish or Tamil. For the 613 missing preferences (N4), propose a short English and Hindi opener.
- Offer eligible slots, correct addresses and landmarks, validate PINs or initiate prepaid. Recap the action and obtain consent. Verify changes before claiming success. Send one reminder on silence, then hand over (K23).
- Suppress STOP immediately. Close abuse politely. Give ops a live filterable queue, conversation takeover and shipment timeline. The [playbook](playbook.md) assigns open address, payment and opt-out cases to the desk.

## Measurement

**Business targets come from B10 and B21–22.** Evaluate pilot brands over four weeks. The definitions below are proposals.

| Measure | Target and measurement |
|---|---|
| Contacted | Reach every eligible NDR within 30 minutes of the failed attempt. Track opener sent, delivery and customer reply separately. Report exclusions. |
| RTO rate | From 31% to below 24%. Divide final returns by shipments in the same mature pilot-brand cohort as the baseline. Confirm that denominator. |
| Re-attempt success | Above 70%. Delivered on the next physical attempt ÷ completed next attempts. |
| Resolved and time | Count distinct verified bookings or RTO decisions. Median under 2 hours from failed attempt, with open cases shown separately. |
| Rescued % and cost | Delivered after NDR ÷ eligible NDR shipments. Divide total pilot cost by these deliveries. Explain costs above ₹10 per rescue (K27). |

## Boundaries and risks

Keep bookings separate from final deliveries. Obtain outcome data before reporting lift. Exclude live WhatsApp, payment processing, autonomous RTO on silence and promises of refunds, discounts or free delivery. [Controls](architecture.md) cover duplicate writes, leaked PII, missed events, stale responses and unwanted contact. Voice and native-script output remain later work.
