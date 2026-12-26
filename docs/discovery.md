# Dellivery NDR Rescue — Discovery & Pilot Scope

## 1. Context & Problem Statement
Dellivery is experiencing an ~18% first-attempt failure rate (NDR) on Cash-on-Delivery (COD) shipments. Currently, a 40-person NDR desk in Gurugram manually calls customers from a spreadsheet, reaching only ~35% of them—typically *after* the courier has already marked the shipment for Return-to-Origin (RTO). Each RTO costs brands **₹150–₹200** in two-way freight, driving brand churn.

## 2. Users & Stakeholders
| Persona | Role | Pain Point | Pilot Need |
| :--- | :--- | :--- | :--- |
| **NDR Desk Agents** (40-person Gurugram team, led by Fatima) | Handle failed deliveries & escalations | Low (~35%) voice reach rate; manual spreadsheet tracking; abusive callers | Unified Ops Console with live conversation view, human takeover, and 1-click TMS overrides |
| **Ops Leadership** (Ritu Malhotra, Head of Last-Mile Ops) | Owns RTO reduction & unit economics | Brands churning due to >31% RTO; no visibility into resolution cost | Live metrics dashboard (rescued %, median TTR, ₹ saved, ₹ LLM cost/rescued shipment < ₹10) |
| **End Customers** | COD shoppers across India | Missed calls, wrong/incomplete addresses, no cash at door | Fast WhatsApp-style chat within 30 min in English, Hinglish, Hindi (Devanagari), or Tamil |
| **TMS Engineering** (Karan) | Maintains legacy TMS API | 30 req/min rate limit, 5xx flakiness, dropped webhooks, duplicate courier bookings | Rate-limited, idempotent (`Idempotency-Key`) polling + write-back with lost-response reconciliation |

## 3. Today's Process vs. Target Pilot Flow
- **Today:** Courier logs NDR → exported to spreadsheet → Gurugram desk calls hours/days later → ~65% unreachable → courier triggers RTO (₹150–₹200 loss).
- **Target Pilot:** Poll TMS `GET /v1/ndr` (primary) + webhook → mask PII → send tailored multilingual chat within 30 min → collect & confirm slot/address/prepaid/RTO (with pincode serviceability check) → idempotent TMS write-back → at most 1 reminder if silent, else hand off to Ops / voice fallback.

## 4. Measurable Success Metrics (4-Week Pilot)
1. **RTO Rate Reduction:** Pilot brands down from **31% to < 24%**.
2. **Re-attempt Success Rate:** **> 70%** on rescheduled/corrected shipments.
3. **Median Time-to-Resolve:** **< 2 hours** (initial outreach within **30 minutes**).
4. **Unit Economics:** Save **₹150–₹200** per rescued shipment while keeping LLM cost **< ₹10 per rescued shipment**.
5. **Zero-Violation Compliance:** 0 PII leaks to third-party LLMs/logs, 0 unauthorized discount/refund promises, 0 post-`STOP` messages, and 0 duplicate courier re-attempts.

## 5. Scope vs. Non-Scope
- **In Scope:**
  - Multilingual AI chat agent (English, Hinglish, Hindi Devanagari, Tamil script/Tanglish) for all 5 NDR reason codes (`CUSTOMER_NOT_REACHABLE`, `FUTURE_DELIVERY_REQUESTED`, `ADDRESS_ISSUE`, `COD_NOT_READY`, `CUSTOMER_REFUSED`).
  - Resilient TMS client (<30 req/min, pagination, backoff+jitter, `Idempotency-Key` + `GET /v1/shipments/{awb}` lost-response reconciliation).
  - Pincode serviceability check (`GET /v1/pincodes/{pincode}` + local validation) before address write-backs.
  - Strict PII masking, no-promise guardrails, immediate `STOP` opt-out, 1-reminder cap, and polite closure on abuse.
  - Single-origin Ops Console (filters, timeline, human takeover, metrics, brand config) + WhatsApp simulator + `/api/eval/*` hooks + outbound voice fallback simulator.
- **Out of Scope (Non-Scope):**
  - Processing refunds, issuing discounts, or waiving shipping/COD fees.
  - Live payment gateway checkout hosting (TMS sends the prepaid payment link).
  - Multi-reminder spam campaigns (>1 reminder) or arguing with abusive/refusing customers.
  - Re-attempt scheduling outside today..+3 days (IST) or on Sundays.

## 6. Operational & Technical Risks
1. **TMS Flakiness & Dropped Responses:** Retrying a timed-out write without checking live TMS state causes duplicate courier runs and penalties. *Mitigation:* Write-ahead intent log + `Idempotency-Key` + `GET /v1/shipments/{awb}` state verification before retry.
2. **Legacy 30 req/min Rate Limit:** Burst polling + write-backs can trigger `429`. *Mitigation:* Client-side sliding-window limiter capped at 25 req/min per key + `Retry-After` backoff.
3. **Legal / PII Exposure:** Sending phone numbers or addresses to external LLMs violates legal policy. *Mitigation:* Deterministic reversible `pii_masker.py` runs before every LLM call and log statement.
4. **Brand Liability from Hallucinated Promises:** Offering even a 10% discount triggers brand chargebacks. *Mitigation:* System prompt rules + deterministic output guardrail blocking refund/discount/waiver language.
