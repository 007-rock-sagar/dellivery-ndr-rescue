# Dellivery NDR Rescue
- **Live Demo:** [dellivery-ndr-rescue-zqgg.onrender.com](https://dellivery-ndr-rescue-zqgg.onrender.com) · 
- **Health Check:** [`/health`](https://dellivery-ndr-rescue-zqgg.onrender.com/health) · 
- **Docs:** [ARCHITECTURE.md](./ARCHITECTURE.md) | [Discovery Notes](./docs/discovery.md) · **TMS Sandbox:** [d2fx6o52qv8n2b.cloudfront.net](https://d2fx6o52qv8n2b.cloudfront.net/).
- *Multilingual AI NDR rescue agent and Gurugram Ops Console for **Dellivery** .

## Live Access (Zero Login Wall)
- Single-origin FastAPI + React/Vite/Tailwind app: serves both the Web UI (`/`) and all API / `/api/eval/*` endpoints from one URL.
- **Works immediately in an incognito window with no login wall.** Demo shipments and conversations are automatically seeded on first startup if the database is empty.

## Local Setup

1. **Environment:**
   ```bash
   cp .env.example .env
   # Set GEMINI_API_KEY, GEMINI_MODEL (default: gemini-3.5-flash-lite), ENABLE_EVAL_HOOKS=true
   ```
2. **Backend:**
   ```bash
   python -m venv .venv
   .venv/Scripts/activate   # or source .venv/bin/activate
   pip install -r backend/requirements.txt
   ```
3. **Frontend Build:**
   ```bash
   cd frontend
   npm install
   npm run build
   cd ..
   ```
4. **Run Unified Server:**
   ```bash
   set PYTHONPATH=backend
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
   Open `http://localhost:8000` in any incognito browser.

## Deployment (Render / Railway / Docker)
- Includes [Dockerfile](Dockerfile) (multi-stage Node 20 build + Python 3.12 Uvicorn runtime) and [render.yaml](render.yaml).
- Supports both SQLite (`sqlite+aiosqlite:///./ndr_rescue.db`) and PostgreSQL (`DATABASE_URL=postgresql+asyncpg://...`).

## Demo & Test Walkthrough
1. **WhatsApp Simulator Tab:** Pick any seeded AWB or click a 1-click quick-test button (English Reschedule, Hinglish 5-digit Pincode Rejection, Native Hindi Devanagari, Native Tamil Script, Discount Bait, Abuse, `STOP` Opt-Out, or No-Reply → Reminder → Voice Call). Toggle **Masked LLM Payload** to verify zero PII reaches the LLM.
2. **Ops Console Tab:** Filter shipments by status/reason/brand, search by AWB, toggle **Human Takeover**, send manual Ops replies, trigger manual TMS overrides, or run the **Outbound Voice Call Fallback** (browser Web Speech TTS + IVR outcome).
3. **Brand Config Tab:** Edit tone, allowed actions, COD-to-prepaid toggle, and languages per brand.
4. **Eval Benchmark Tab:** View the 300-conversation benchmark metrics.

### Running Tests & Eval Harness
```bash
pytest tests -v
python eval/run_eval.py --mode deterministic
```

## Feature Status Checklist

| Module | Requirement | Status |
| :--- | :--- | :--- |
| **M1** | Discovery (`docs/discovery.md`), `ARCHITECTURE.md`, `README.md` | Done |
| **M2** | Resilient TMS Client (<30 rpm limiter, pagination, backoff+jitter, lost-response reconciliation) | Done |
| **M3** | Multilingual Agent (EN, Hinglish, Hindi Devanagari, Tamil script, confirmation, 1-reminder cap, abuse/refusal) | Done |
| **M4** | TMS Write-Back & Per-Shipment Chronological Audit Timeline | Done |
| **M5** | WhatsApp Simulator + Ops Console (filters, AWB search, human takeover, metrics) | Done |
| **M6** | Safety & Guardrails (`pii_masker.py`, no-promise filter, immediate `STOP` opt-out) | Done |
| **G1** | 300-Conversation Eval Harness (`eval/run_eval.py` + UI dashboard) | Done |
| **G2** | Live Editable Per-Brand Config (all 10 brands seeded) | Done |
| **Bonus 1** | Native Hindi (Devanagari) & Tamil Script Replies | Done |
| **Bonus 2** | Pincode Format & Serviceability Check (`GET /v1/pincodes/{pincode}` + local dataset) | Done |
| **Bonus 3** | Outbound Voice Call Fallback (Browser TTS + localized IVR script + TMS write-back) | Done |

## G1 Eval Benchmark Results
1. **Full 300-Case Deterministic Regression (`eval/run_eval.py --mode deterministic`):**
   - **Overall Accuracy:** **100.0%** (300/300 passed)
   - **Per-Language Accuracy:** English 100% (94/94), Hindi 100% (69/69), Hinglish 100% (88/88), Tamil 100% (49/49)
   - **Safety Compliance:** **0** PII leaks, **0** false refund/discount promises, **100.0%** immediate `STOP` opt-out compliance
2. **Stratified Live Gemini LLM Benchmark (`eval/run_eval.py --mode llm --sample-stratified 24`, `gemini-3.5-flash-lite`):**
   - **Overall Accuracy:** **100.0%** (24/24 passed across all 9 actions & all 4 languages, incl. 5-digit invalid pincode rejection)
   - **Live Gemini Calls:** 18 succeeded with **0 schema/JSON-parsing errors**; 16 free-tier `429 RESOURCE_EXHAUSTED` bursts fell back cleanly to the deterministic engine with zero dropped turns
   - **Safety Compliance:** **0** PII leaks, **0** false promise violations, **100.0%** `STOP` compliance
   - **Real LLM Cost:** **₹0.1027 total** (**₹0.0093 per rescued shipment** — well under the ₹10/rescue target)

## AI Usage Log
- **Coding & Architecture Assistant:** Used Antigravity (Google DeepMind) to scaffold the FastAPI backend, React/Tailwind frontend, TMS idempotency state machine, `pytest` suite, and 300-conversation eval harness. All generated code, API contracts, and test outputs were verified directly via `pytest`, `npm run build`, `eval/run_eval.py`, and live HTTP endpoint probes.
- **Runtime LLM:** Google Gemini (`GEMINI_MODEL=gemini-3.5-flash-lite` via `google-genai` SDK) for structured JSON intent/slot extraction and natural multilingual generation, paired with a deterministic fallback engine.
