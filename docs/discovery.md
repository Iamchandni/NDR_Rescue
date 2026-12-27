# Dellivery NDR Rescue: Discovery

## Stakeholders and users

- Customers receiving failed-delivery outreach; they need a clear, language-matched way to resolve delivery problems or opt out.
- Delivery operations agents; they review exceptions, take over conversations, assign work, and verify outcomes.
- Dellivery operations leadership; they monitor RTO, re-attempt success, resolution time, and cost.
- TMS and integration owners; they define supported reads, writes, authorization, slot windows, serviceability, and opt-out behavior.
- Brand owners; they configure customer-facing tone and permitted actions.

## Current workflow and problem

The 40-person NDR desk in Gurugram calls from a spreadsheet and reaches about 35% of customers, often after a shipment is marked for return. About 18% of COD shipments fail on the first attempt. RTO costs the brand INR 150–200 in two-way freight. The brief gives a 31% pilot-brand RTO baseline and a target below 24%. Late/manual outreach, unresolved customer intent, and unverified TMS updates can lead to avoidable RTO and poor customer experience.

## Scope

- Poll and deduplicate NDRs; reach every eligible customer within 30 minutes.
- Support English, Hindi, Hinglish, and Tamil, preserving Roman Hinglish and customer script preference.
- Resolve through confirmed and validated re-attempt, address correction, prepaid flow, or authorized RTO.
- Keep a persistent operation ledger, reminder/opt-out controls, append-only shipment timeline, and human takeover.
- Provide operations inbox, assignment, takeover, messaging controls, and metrics.
- Evaluate all 300 supplied gold conversations. Gold actions include reattempt, address_update, prepaid, rto, opt_out, no_reply, close_politely, no_promise, and redirect.

## Non-scope

- Inventing TMS contracts or scheduling, serviceability, payment, or authorization rules.
- Discounts, refunds, or delivery guarantees not authorized by policy/TMS.
- Voice outreach in the pilot baseline.
- Public deployment or GitHub publication without repository ownership and release access.

## Success metrics

Targets from the brief: contact every eligible customer within 30 minutes; reduce pilot-brand RTO below 24% from 31%; exceed 70% re-attempt success; median resolution below 2 hours; cost per rescued shipment below INR 10, pending an agreed cost definition. Track on-time outreach, verified outcomes, duplicate bookings (target zero), STOP suppression, takeovers, and reminder compliance. Definitions and denominators need agreement before reporting.

## Risks and assumptions

- **Blocking:** TMS API documentation/sandbox is inaccessible in this session. Exact endpoint contracts, payloads, response schemas, slot windows, and timezone cannot yet be asserted.
- The local pack contains 2,000 NDR events with 2,000 distinct IDs across 10 brands, and 300 distinct gold cases. NDR reason counts: customer not reachable 757, address issue 462, customer refused 266, future delivery requested 270, COD not ready 245.
- Gold languages: English 94, Hindi 69, Hinglish 88, Tamil 49. It includes 21 no-response cases, 15 opt-outs, and 11 pincode-rejection cases.
- Pilot README says NDR pages contain 50 records, polling is required because the webhook may drop events, rate limit is 30 requests/minute/key, and writes deduplicate with an `Idempotency-Key`. These statements do not define all API contracts.
- Customer identity, consent basis, retention, access roles, and production deployment still need owner confirmation.
- Sunday exclusion and date range are specified by the prompt. TMS-defined slot windows and timezone remain unknown.
- PostgreSQL is assumed as durable source of truth; Redis cannot be the sole store for operations or reminders.

## Discovery gate

Before real TMS writes, inspect the API specification/sandbox for NDR reads, shipment lookup, re-attempt, address/serviceability, payment, RTO, opt-out, idempotency and lost-response reconciliation, and slot/timezone behavior. Review this note and the accompanying architecture and implementation plan against the source contracts.
