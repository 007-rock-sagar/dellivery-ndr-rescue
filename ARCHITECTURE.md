# Dellivery NDR Rescue — System Architecture

## 1. High-Level Architecture

```mermaid
flowchart LR
    U[Customer / Evaluator] -->|WhatsApp UI or /api/eval/*| API[FastAPI Single-Origin App]
    OPS[Gurugram Ops Desk] -->|Ops Console / Voice IVR| API

    subgraph Core["Backend Services (backend/app)"]
        API --> ORCH[Orchestrator State Machine]
        ORCH --> PII[pii_masker.py\nReversible Tokens + Log Filter]
        ORCH --> GR[guardrails.py\nSTOP / No-Promise / IST Date]
        ORCH --> PIN[pincode_service.py\n6-Digit + Serviceability]
        ORCH --> LLM[llm_agent.py\nGemini + Deterministic Fallback]
        ORCH --> TMS[tms_client.py\n<30rpm Limiter + Idempotency]
    end

    PII -->|Masked Prompts Only| LLM
    ORCH --> DB[(SQLite / PostgreSQL\nShipments, Convs, Timeline, Intents)]
    TMS -->|Bearer Key + Idempotency-Key| SANDBOX[Dellivery TMS Sandbox]
```

## 2. Database Data Model

- **`shipments`**: `awb` (PK), `ndr_id`, `brand`, `reason_code`, `courier_remark`, `attempt_no`, `payment_mode`, `cod_amount`, Fernet-encrypted `customer_name_enc` / `customer_phone_enc` / `address_json_enc`, `items_json`, `tms_status`, `tms_api_key_hash`.
- **`conversations`**: `id` (PK), `awb` (FK), `language` (`en | hinglish | hi | ta`), `status` (`active | awaiting_confirmation | resolved | opted_out | handed_to_ops | closed_politely`), `pending_action_json`, `final_action`, `reminder_sent`, `human_takeover`, `opted_out`, Fernet-encrypted `tms_api_key_enc`, `llm_tokens_in`, `llm_tokens_out`, `llm_cost_inr`, `resolved_at`.
- **`messages`**: `id` (PK), `conversation_id` (FK), `sender` (`customer | agent | ops | system`), `text`, `masked_prompt_preview`.
- **`timeline_events`**: `id` (PK), `awb`, `conversation_id`, `event_type`, PII-masked `payload_json`, `created_at`.
- **`tms_write_intents`**: `idempotency_key` (PK = `sha256(tms_api_key_hash + awb + endpoint + canonical_payload)`), `awb`, `tms_api_key_hash`, `endpoint`, `payload_json`, `status` (`pending | succeeded | failed_permanent`), `response_json`, `attempts`.
- **`brand_configs`**: `brand` (PK), `tone`, `allowed_actions_json`, `allowed_languages_json`, `allow_cod_to_prepaid`.

## 3. TMS Lost-Response Idempotency State Machine

```mermaid
stateDiagram-v2
    [*] --> CheckLocalIntent: Build Idempotency-Key
    CheckLocalIntent --> ReturnCached: status == succeeded
    CheckLocalIntent --> InsertPending: new intent
    InsertPending --> PostToTMS: POST + Idempotency-Key (<25 rpm)
    PostToTMS --> MarkSucceeded: HTTP 2xx
    PostToTMS --> ReconcileLiveState: Timeout / 5xx / Dropped Response
    ReconcileLiveState --> MarkSucceeded: GET /v1/shipments/{awb} shows applied
    ReconcileLiveState --> BackoffRetry: Not applied yet
    BackoffRetry --> PostToTMS: Same Idempotency-Key
    MarkSucceeded --> [*]
```

## 4. PII Vault & Masking Flow
1. Raw customer PII (`name`, `phone`, `address.line1`) is encrypted at rest in `shipments` using Fernet (`APP_SECRET_KEY`).
2. Before any LLM call or `timeline_events` write, `PiiMasker` replaces names, phones, addresses, and emails with deterministic reversible tokens (`[NAME_1]`, `[PHONE_1]`, `[ADDR_1]`, `[EMAIL_1]`).
3. `PiiLogFilter` is attached to Python's root logger to redact phone numbers and emails from all application logs.
4. `masked_prompt_preview` is stored on agent messages so evaluators can inspect the exact masked payload in the UI.

## 5. Key Engineering Trade-offs
- **Single-Origin Deployment:** Serving the compiled React SPA (`frontend/dist`) directly from FastAPI eliminates CORS complexity and deploys as one URL with zero login wall.
- **Polling + Idempotent Write-Ahead Log:** Because TMS webhooks can drop events and responses can drop after server-side writes, polling `/v1/ndr` + reconciling `/v1/shipments/{awb}` before retrying guarantees zero duplicate courier bookings.
- **Structured LLM + Deterministic Fallback:** Gemini (`GEMINI_MODEL` from `.env`) handles natural multilingual extraction, while a deterministic rule/regex engine guarantees zero-cost offline evals and graceful degradation under rate limits.
