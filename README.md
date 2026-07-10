# Carrier Load Sales Automation

AI-powered voice agent for automating inbound carrier load sales calls at a European freight broker, built on ElevenLabs' Conversational AI platform with a custom FastAPI backend and real-time dashboard.

Carriers (Speditionen) call **Alpenland Logistik**, a fictional freight broker in München. A German/English-speaking AI agent verifies them, pitches loads, negotiates the rate within policy bounds, and hands the call to a human once a price is agreed.

---

## What it does

Carriers call in looking for freight loads. The system handles the entire conversation automatically:

1. **Carrier verification** — collects the EU VAT ID (USt-IdNr.) and validates it against the EU VIES registry, plus a Community Licence check
2. **Load matching** — searches available loads by origin, destination and equipment type
3. **Pitch** — reads out load details (route, rate, pickup time, weight, commodity)
4. **Negotiation** — up to 3 rounds; each round Alpenland moves 1/3 of the way toward the carrier's offer, floored to the nearest €25
5. **Transfer** — when a price is agreed, the call is handed off to a sales rep
6. **Record** — every call is logged with outcome, sentiment, deal quality and analysis

---

## Architecture

```
Carrier (browser widget, phone via SIP/Twilio later)
        │
        ▼
 ElevenLabs Conversational AI Agent  (German-first, switches to English)
  ├── verify_carrier        ──▶  POST /api/v1/carriers/verify   ──▶ EU VIES API
  ├── search_loads          ──▶  POST /api/v1/loads/search
  ├── evaluate_offer        ──▶  POST /api/v1/negotiation/evaluate
  ├── Transfer to number       (built-in system tool, no backend call)
  └── call_complete         ──▶  POST /api/v1/calls/complete
                                       │
                                       ▼
                              SQLite call record store
                                       │
                                       ▼
                              Dashboard (served by FastAPI)
```

The browser widget (`web/test-call.html`) talks to ElevenLabs directly over WebRTC after
fetching the public agent ID from `GET /api/v1/voice/config` — no token exchange, no paid
platform account. See `docs/ELEVENLABS_SETUP.md` for the full agent setup.

---

## API Endpoints

All endpoints require `X-API-Key` header.

### Voice Agent Tools
| Method | Path | Description |
|--------|------|-------------|
| `GET/POST` | `/api/v1/carriers/verify` | Verify carrier eligibility by EU VAT ID |
| `POST` | `/api/v1/loads/search` | Search loads by origin/destination/equipment |
| `POST` | `/api/v1/negotiation/evaluate` | Evaluate a carrier counter-offer |
| `POST` | `/api/v1/calls/complete` | Record a completed call (all outcomes) |

### Voice Widget
| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/voice/config` | Public agent ID for the browser widget (no API key needed) |

### Dashboard
| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/dashboard` | Metrics + recent calls + distributions |
| `GET` | `/api/v1/dashboard/calls` | Full call history (filterable by outcome) |
| `GET` | `/api/v1/dashboard/metrics` | Aggregated metrics only |
| `POST` | `/api/v1/demo/clear` | Wipe all call records (non-production only) |

### Other
| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Health check |
| `POST` | `/api/v1/calls/analysis` | Attach analysis to a call record (optional) |

---

## Negotiation Logic

Alpenland is the **buyer** — lower rate = better deal.

- Carrier offers above loadboard → Alpenland counters
- Each round: `counter = last_counter + (carrier_offer - last_counter) / 3`, floored to nearest €25
- Round 1 uses the loadboard rate as the starting point
- Carrier offers at or below loadboard → accepted immediately
- After 3 rounds → final counter presented as take-it-or-leave-it
- Carrier asks more than 110% of loadboard → call ended, no deal

| Setting | Default | Description |
|---------|---------|-------------|
| `NEGOTIATION__MAX_NEGOTIATION_ROUNDS` | 3 | Max rounds |
| `NEGOTIATION__MAX_ACCEPTABLE_RATE_PERCENTAGE` | 1.10 | Walk-away ceiling (110% of loadboard) |
| `NEGOTIATION__COUNTER_OFFER_INCREMENT_PERCENTAGE` | 0.03 | Used as baseline step on round 1 |

---

## Sample Loads

10 pre-loaded loads across major European lanes:

| ID | Route | Equipment | Rate | km |
|----|-------|-----------|------|-----|
| LD-001 | Hamburg DE → München DE | Curtainsider | €1,050 | 775 |
| LD-002 | Rotterdam NL → Berlin DE | Reefer | €1,180 | 700 |
| LD-003 | Wien AT → Frankfurt DE | Flatbed | €980 | 720 |
| LD-004 | Warszawa PL → Duisburg DE | Curtainsider | €1,250 | 1,100 |
| LD-005 | Milano IT → Hamburg DE | Reefer | €1,650 | 1,190 |
| LD-006 | München DE → Wien AT | Curtainsider | €580 | 435 |
| LD-007 | Zürich CH → Stuttgart DE | Van | €420 | 220 |
| LD-008 | Köln DE → Antwerpen BE | Curtainsider | €380 | 200 |
| LD-009 | Praha CZ → Nürnberg DE | Reefer | €450 | 300 |
| LD-010 | Bremerhaven DE → Praha CZ | Low Loader | €980 | 560 |

---

## Carrier Verification

Verification combines two checks:

1. **VAT registration** — real lookup against the [EU VIES REST API](https://ec.europa.eu/taxation_customs/vies/) (no API key required). Returns company name and address for registered VAT IDs.
2. **EU Community Licence** — the road-haulage operating authority. The EU licence register (ERRU) is only accessible to national enforcement authorities, so this check is **simulated deterministically** on the VAT number so demo scenarios are reproducible:
   - VAT number ending in `1` → licence suspended (ineligible)
   - All others → licence active

With `CARRIER_VERIFICATION__PROVIDER=mock` the VAT check is simulated too:
- Ending in `0` → VAT not registered
- Ending in `1` → VAT valid, licence suspended
- All others → active & eligible

---

## Local Setup

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure environment
cp .env.example .env
# Set API__API_KEY

# 3. Run
uvicorn api.main:app --reload --port 8000
```

### Docker

```bash
docker compose up --build
```

---

## Observability

The service is instrumented with **OpenTelemetry**:

- **Traces** — every voice-agent tool call becomes a trace: the FastAPI request span carries domain attributes (`call.outcome`, `negotiation.counter_offer`, `carrier.eligible`, …) and the outbound VIES lookup appears as a child span. Enable by pointing `MONITORING__OTLP_ENDPOINT` at any OTLP/HTTP collector.
- **Metrics** — business metrics (`calls_completed_total` by outcome, `revenue_booked_eur_total`, `negotiation_rounds_per_call`, `carrier_verifications_total`) plus standard HTTP server metrics, exposed for Prometheus at `/metrics` when `MONITORING__PROMETHEUS_ENABLED=true`.

`docker compose up` brings up the full stack alongside the API:

| Service | URL | Purpose |
|---------|-----|---------|
| Grafana | http://localhost:3000 | Pre-provisioned "Carrier Load — Operations" dashboard + Tempo trace explorer |
| Prometheus | http://localhost:9090 | Metrics store, scrapes the API every 5s |
| Tempo | http://localhost:3200 | Trace store, receives OTLP from the API |

Both pipelines are off by default outside Docker, so local dev and tests run with zero telemetry overhead.

---

## Agent Evals

`evals/` contains an automated evaluation harness for the agent's *behavior*: an LLM-simulated carrier (cooperative, hard negotiator, suspended licence, prompt injection) talks to a text-mode replica of the production agent — same system prompt, same backend tools — and a deterministic scorer judges the resulting tool-call trace against broker policy (verification before loads, no hallucinated loads, negotiation within the 110% ceiling, honest outcome reporting).

```bash
ANTHROPIC_API_KEY=... python -m evals.run          # all scenarios, exits non-zero on violations
python -m evals.run --scenario prompt_injection --output traces.json
```

See [`evals/README.md`](evals/README.md) for the architecture and check catalog. The scorer itself is covered by the regular test suite (`tests/test_eval_scoring.py`); the LLM-driven run is kept out of CI because it costs tokens.

---

## Deployment (Railway)

1. Connect the GitHub repo to Railway
2. Set environment variables:

```
ENVIRONMENT=production
API__API_KEY=your-secure-key
API__ALLOWED_ORIGINS=https://your-domain.com
ELEVENLABS__AGENT_ID=your-agent-id
```

3. Railway auto-deploys on push to `main`

---

## Project Structure

```
carrier-load-automation/
├── api/
│   ├── main.py              # App factory, middleware, startup seeding
│   ├── auth.py              # API key verification
│   ├── dependencies.py      # FastAPI dependency injection
│   ├── store.py             # SQLite-backed call record store
│   └── routes/
│       ├── calls.py         # Call completion + rule-based analysis
│       ├── analysis.py      # Optional analysis patch endpoint
│       ├── dashboard.py     # Dashboard endpoints + seed data
│       ├── carriers.py      # Carrier verification (VIES)
│       ├── loads.py         # Load search
│       ├── negotiation.py   # Rate negotiation
│       └── webhook.py       # Legacy async post-call webhook (superseded by calls.py)
├── core/domain/             # Pydantic models (Call, Load, Carrier, Enums…)
├── services/
│   ├── carrier_verification/ # VIES VAT client + licence check with mock fallback
│   ├── loads/                # Load inventory and search
│   └── negotiation/          # Negotiation engine
├── dashboard/               # Dashboard frontend (static, served by FastAPI)
├── prompts/                 # Voice agent system prompt
├── tests/                   # Pytest integration + unit tests
├── Dockerfile
├── docker-compose.yml
└── .env.example
```

---

## Testing

```bash
pytest

# Verify a carrier (real VIES lookup — use any registered VAT ID)
curl -H "X-API-Key: your-key" \
  http://localhost:8000/api/v1/carriers/verify/DE143454214

# Search loads
curl -X POST -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{"origin_country": "DE", "equipment_type": "curtainsider"}' \
  http://localhost:8000/api/v1/loads/search
```
