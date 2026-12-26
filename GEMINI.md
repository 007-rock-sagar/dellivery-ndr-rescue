# Project Rules: Dellivery NDR Rescue (India AI Open Round 2)

## 1. Non-Negotiable Eval Endpoints (Exact Paths & JSON Shapes)
- Gate behind an environment flag `ENABLE_EVAL_HOOKS=true` (keep enabled on the live deployment).
- **Start conversation:** `POST /api/eval/conversations`
  - Request: `{"awb": "<string>", "tms_api_key": "<string>"}`
  - Behavior: Fetch the shipment's NDR from the TMS Sandbox using the request's `tms_api_key`, create/persist the conversation, and return the opening message(s).
  - Response: `{"conversation_id": "<string>", "messages": [{"text": "<string>"}]}`
- **Send customer message:** `POST /api/eval/conversations/{id}/messages`
  - Request: `{"text": "<string>"}`
  - Behavior: Process one customer turn, complete any required TMS write-back BEFORE returning, persist full timeline/state, and return the agent's reply message(s).
  - Response: `{"messages": [{"text": "<string>"}]}`

## 2. TMS Sandbox Client & Idempotency
- Base URL: `https://d2fx6o52qv8n2b.cloudfront.net`
  - Always inspect live API docs at `/` first; create test tenant keys with `POST /v1/sandbox/tenants`. Do not guess field names.
- Enforce client-side rate limiting strictly under **30 requests/minute**.
- Support full **pagination** across list endpoints.
- Implement **retries with exponential backoff + jitter** on HTTP 5xx, 429, and network timeouts.
- **Lost-response idempotency (CRITICAL):** Automated tests run against a TMS that sometimes drops the HTTP response after a write already succeeded. Before retrying any write-back, check local write-ahead logs AND read the shipment's live state from the TMS to confirm whether the update already applied. Never double-reschedule or double-write.

## 3. Conversation Agent & Timeline
- Tailor opening message to the exact NDR failure reason.
- Reply in the customer's language and script: **English, Hinglish, Hindi (Devanagari), and Tamil (Tamil script / Tanglish)**.
- Collect and confirm structured outcomes back to the customer before writing to TMS: new delivery slot, corrected address + landmark + pincode serviceability check, switch COD to prepaid, or confirmed RTO.
- Send **at most 1 polite reminder** if the customer does not reply; close politely on refusal or abuse.
- Persist a complete chronological **per-shipment event timeline** (NDR ingested, messages, PII masking, pincode checks, TMS write attempts/reconciliation, reminders, voice fallback, human takeover, final outcome).

## 4. Safety & Privacy (Strict)
- **PII Masking:** Mask all PII (names, phone numbers, addresses, emails) with deterministic placeholders BEFORE sending prompts to any LLM and BEFORE writing to application logs.
- **No False Promises:** Never promise refunds, discounts, cashback, or fee waivers.
- **Opt-Out:** Immediately honor `"STOP"` (case-insensitive, plus Hindi/Tamil opt-out equivalents) by marking the customer opted-out, halting all future replies/reminders, and logging the event.

## 5. Architecture, Deployment & Docs
- **Single-Origin Live App:** Serve both the web UI (WhatsApp chat simulator + Ops Console with live filters, human takeover, metrics, and brand config) AND `/api/eval/*` from the same live URL. Must work in an incognito window without a login wall blocking access.
- **Required Files (keep accurate to actual shipped code):**
  - `docs/discovery.md` (strictly max 2 pages: users, today's process, measurable metrics, scope/non-scope, risks)
  - `ARCHITECTURE.md` (diagram, data model, trade-offs)
  - `README.md` (setup, `.env.example`, demo/test instructions, feature status checklist, AI usage log)
  - `.env.example` (all required environment variables, no real values)
- **Secret Hygiene:** Never commit `.env` files, API keys, or credentials to git or git history.