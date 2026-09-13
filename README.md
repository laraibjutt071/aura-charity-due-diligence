# AURA — Charity Due Diligence Agent

## Problem

Donors have no easy way to check whether a US charity is financially healthy,
well-run, and free of recent controversy before they give. Public data exists
(IRS filings, nonprofit databases, news) but is scattered, slow to gather, and
hard to interpret without domain expertise. AURA is an agentic AI system that
will automate this due-diligence process: identify a charity, pull real
filing/financial data, calculate health metrics deterministically, search for
news risk signals, critique the evidence it gathers, and produce a
confidence-aware verdict.

## Phase 1-4 Scope

**Phase 1** built the foundation: project structure, configuration, FastAPI,
Streamlit shell, Anthropic Claude integration, a minimal LangGraph, logging,
error handling, Docker, and tests.

**Phase 2** added real **Charity Identification & Verification**: a
Claude-backed intake agent turns a natural-language request into a
structured search query, a real ProPublica Nonprofit Explorer API client
looks up candidate organizations, and a deterministic identity-resolution
step decides whether AURA can verify a single organization, must flag
multiple ambiguous matches, or found nothing.

**Phase 3** added real **Form 990 Filing Intelligence**: once an organization
is verified, AURA retrieves every filing ProPublica has on record for its
EIN, deterministically selects the best usable one (preferring recency,
but never pretending an unprocessed filing is usable), and extracts
traceable financial facts from it - contributions, revenue, expenses,
assets, liabilities, and (where the specific form type reports them)
net assets and grants paid.

**Phase 4** adds a **Financial Health Engine**: deterministic Python
calculates ratios (program/management/fundraising expense ratios,
fundraising cost-per-dollar-raised, revenue/expense ratio, asset/liability
ratio, net surplus/deficit, grants-paid ratio) purely from Phase 3's
evidence - no LLM, no invented formulas. A metric whose required fields
the source filing doesn't report is always `not_calculable` with a stated
reason, **never a fabricated value or a silent 0**. No health scores,
grades, news search, critic, retry loop, or donation verdict exist yet -
those are Phase 5+.

- Natural-language → structured `CharitySearchQuery` (Claude + deterministic EIN regex)
- Real ProPublica Nonprofit Explorer API client (`app/services/propublica_client.py`)
- Deterministic, explainable identity resolution (EIN match → name/state similarity → confidence)
- Real Form 990/990-EZ/990-PF filing retrieval, deterministic selection, and per-form-type parsing
  (`app/services/filing_service.py`, `filing_selection.py`, `form990_parser.py`)
- Deterministic financial ratio calculator (`app/services/financial_metrics.py`) - 8 metrics,
  each with an explicit formula, its source fields, and a `calculated`/`not_calculable` status
- LangGraph: `intake → charity_lookup → resolve_identity → filing_fetch → filing_select →
  filing_parse → financial_health`, with conditional routing on identity status (only `verified`
  proceeds past identification)
- `POST /api/v1/charities/identify`, `POST /api/v1/charities/{ein}/filings`, and
  `POST /api/v1/charities/{ein}/financial-metrics` FastAPI endpoints
- Streamlit chatbot wired to the real workflow, with live per-node investigation progress, a
  financial evidence dashboard, and a metrics dashboard (raw figures/ratios only — no judgments)
- Test suite (mocked by default; optional live ProPublica + live Claude tests)

## Architecture

```
User
  │
  ▼
Streamlit UI  (ui/streamlit_app.py)  ───┐
  │                                     │ (in-process, same as FastAPI routes)
  ▼                                     ▼
FastAPI       (app/main.py, app/api/routes/)
  │
  ▼
LangGraph     (app/agents/graph.py)
  │
  │  intake ──▶ charity_lookup ──▶ resolve_identity
  │     │              │                  │
  │     ▼              ▼            (verified only)
  │  Claude       ProPublica              │
  │ (identity)    (search/EIN)            ▼
  │                              filing_fetch ──▶ filing_select ──▶ filing_parse ──▶ financial_health
  │                                    │                │                 │                 │
  │                                    ▼                ▼                 ▼                 ▼
  │                              ProPublica      Deterministic      Deterministic      Deterministic
  │                              (filings)        selection          Form 990           ratio calculator
  │                                                (no LLM)          parsing (no LLM)    (no LLM)
```

The Streamlit UI calls the LangGraph workflow directly in-process (same
pattern established in Phase 1) rather than over HTTP, so the demo doesn't
require a separate FastAPI process running; the FastAPI service independently
exposes identification, filing retrieval, and financial metrics as their own
endpoints for programmatic/API consumers. All paths share the exact same
graph, agents, and services — no logic is duplicated between them.

The LLM layer is abstracted behind `app.llm.provider.LLMProvider` so the rest
of the app never depends on the Anthropic SDK directly — `AnthropicProvider`
is the only concrete implementation, and it is the sole LLM backend for AURA.
No other LLM vendor is used anywhere in this project. Identity resolution,
filing selection/parsing, and financial ratio calculation are all
**deterministic Python, never an LLM call** — every confidence score, every
extracted financial figure, and every computed ratio is explainable,
reproducible, and traceable back to the exact source field(s) it came from.
A figure or ratio the source filing can't support is always `null`
(`not_calculable`), never a guessed or defaulted `0`.

## Project Structure

```
app/
  main.py                     FastAPI entrypoint
  api/routes/health.py        GET /health, GET /health/llm
  api/routes/charities.py     POST /api/v1/charities/identify
  api/routes/filings.py       POST /api/v1/charities/{ein}/filings
  api/routes/metrics.py       POST /api/v1/charities/{ein}/financial-metrics
  core/config.py              Centralized settings (pydantic-settings)
  core/logging.py             Structured logging setup
  core/errors.py              Error hierarchy + FastAPI exception handlers
  llm/provider.py             LLMProvider abstract interface
  llm/anthropic_provider.py   Claude implementation
  agents/graph.py             LangGraph state + all seven workflow nodes
  agents/intake.py            Claude-backed NL -> CharitySearchQuery agent
  services/propublica_client.py     Real ProPublica API client (org search/lookup + filings)
  services/identity_resolution.py   Deterministic candidate matching + confidence
  services/filing_service.py        Filing fetch orchestration
  services/filing_selection.py      Deterministic "which filing to use" logic
  services/form990_parser.py        Deterministic per-form-type financial extraction
  services/financial_metrics.py     Deterministic ratio/metric calculator
  schemas/common.py           Shared Pydantic response models
  schemas/charity.py          CharitySearchQuery, OrganizationCandidate, etc.
  schemas/filing.py           FilingRecord, FinancialEvidence, FilingSelectionResult
  schemas/metrics.py          FinancialMetric, FinancialMetricsResult
ui/
  streamlit_app.py            Streamlit entrypoint
  components/                 Header, chat input, empty state, activity,
                               result card, filing card, evidence dashboard,
                               metrics dashboard, filing history, error states
  styles/aura.css             AURA design system
tests/                        pytest suite
Dockerfile / docker-compose.yml
```

## Setup

Requires Python 3.11+.

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # then edit .env and set ANTHROPIC_API_KEY
```

## Environment Variables

See [.env.example](.env.example) for the full list with descriptions.

| Variable | Required | Default | Notes |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | — | Never commit a real key. |
| `AURA_MODEL` | No | `claude-opus-5` | Any verified current Anthropic model ID. |
| `AURA_MAX_TOKENS` | No | `4096` | Max output tokens per Claude response. |
| `AURA_TEMPERATURE` | No | unset | Only set if your chosen model supports sampling alongside its default thinking mode — see note below. |
| `APP_ENV` | No | `development` | Shown in logs and the UI badge. |
| `LOG_LEVEL` | No | `INFO` | `DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL`. |
| `PROPUBLICA_TIMEOUT` | No | `10.0` | Seconds before a ProPublica API call times out. |
| `RUN_LIVE_LLM_TEST` | No | `false` | Set `true` to enable the one live Anthropic test. |
| `RUN_LIVE_INTEGRATION_TESTS` | No | `false` | Set `true` to enable the live ProPublica tests. |

ProPublica's Nonprofit Explorer API is public and requires no API key.

**Note on `AURA_TEMPERATURE`:** current-generation Claude models (including
the default `claude-opus-5`) run adaptive extended thinking by default, and
the Anthropic API rejects custom sampling temperature in combination with
thinking. `AURA_TEMPERATURE` is left unset by default for this reason; the
provider only sends it to the API if you explicitly configure it.

## Anthropic Setup

AURA uses **Anthropic Claude** as its only LLM provider. No OpenAI, Gemini,
Ollama, or other third-party/local models are used.

1. Get an API key from https://console.anthropic.com/
2. Put it in `.env` as `ANTHROPIC_API_KEY=...` (never hardcode it in source)
3. The model is centrally configured via `AURA_MODEL` (see
   `app/core/config.py` for the list of verified model IDs) — change it
   without touching any application code.

## API Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Basic liveness check. |
| GET | `/health/llm` | Claude configuration check (`?live=true` for a real, minimal-cost connectivity check). |
| POST | `/api/v1/charities/identify` | Run the identification workflow on a natural-language query. |
| POST | `/api/v1/charities/{ein}/filings` | Retrieve and parse Form 990 filing evidence for a verified EIN. |
| POST | `/api/v1/charities/{ein}/financial-metrics` | Retrieve filing evidence and compute financial ratios for a verified EIN. |

Example:

```bash
curl -X POST http://localhost:8000/api/v1/charities/identify \
  -H "Content-Type: application/json" \
  -d '{"query": "Check the American Red Cross"}'
```

Response shape (`status` is one of `verified` / `ambiguous` / `not_found`):

```json
{
  "status": "verified",
  "organization": {"name": "...", "ein": "...", "state": "...", "classification": "..."},
  "confidence": "HIGH",
  "reasons": ["Exact name match"],
  "candidates": [],
  "source": "ProPublica Nonprofit Explorer"
}
```

```bash
curl -X POST http://localhost:8000/api/v1/charities/53-0196605/filings
```

Response shape (`filing_status` is one of `selected` / `no_filing` /
`unusable_filing` / `unsupported_form` / `insufficient_evidence`):

```json
{
  "ein": "53-0196605",
  "organization_name": "American National Red Cross",
  "filing_status": "selected",
  "selection_reason": "Selected the most recent usable Form 990 filing (tax year 2023) for the verified EIN.",
  "selected_filing": {"filing_year": 2023, "form_type": "990", "document_url": "..."},
  "financial_evidence": {
    "total_revenue": 3217077611,
    "total_expenses": 2971106889,
    "program_service_expenses": null,
    "fields_missing": ["program_service_expenses", "management_general_expenses", "..."]
  },
  "available_filings": ["..."]
}
```

Financial figures the source filing doesn't report are always `null` -
never a guessed or defaulted `0`. See [PHASE_3_REPORT.md](PHASE_3_REPORT.md)
§5-6 for exactly which fields each Form 990 variant reports.

```bash
curl -X POST http://localhost:8000/api/v1/charities/53-0196605/financial-metrics
```

Response shape (each metric's `calculation_status` is `calculated` or
`not_calculable`):

```json
{
  "ein": "53-0196605",
  "organization_name": "American National Red Cross",
  "filing_status": "selected",
  "financial_metrics": {
    "metrics_status": "partial",
    "filing_freshness": "aging",
    "metrics": [
      {"metric": "revenue_expense_ratio", "value": 1.08, "unit": "ratio", "calculation_status": "calculated", "formula": "total_revenue / total_expenses"},
      {"metric": "program_expense_ratio", "value": null, "unit": "percent", "calculation_status": "not_calculable", "calculation_reason": "Missing required field(s) in the source filing: program_service_expenses."}
    ]
  }
}
```

A metric is never silently skipped or defaulted to 0 - it always reports
`calculated` with a value, or `not_calculable` with the exact missing
field(s). See [PHASE_4_REPORT.md](PHASE_4_REPORT.md) for the full list of
8 metrics and their formulas.

## Run Locally

```bash
# FastAPI (from repo root, with venv active)
uvicorn app.main:app --reload
# -> http://localhost:8000/health
# -> http://localhost:8000/health/llm
# -> POST http://localhost:8000/api/v1/charities/identify

# Streamlit (separate terminal)
streamlit run ui/streamlit_app.py
# -> http://localhost:8501

# Tests
pytest
```

## Docker

```bash
docker compose up --build
```

- FastAPI: http://localhost:8000
- Streamlit: http://localhost:8501

`.env` is used at container runtime via `env_file` — it is never copied into
the image, so secrets never end up baked into a built image layer.

## Testing

```bash
pytest
```

By default, all tests run against **mocked** Anthropic and ProPublica clients
— no network calls, no API credits consumed. This covers configuration, the
FastAPI routes (health, charity identification, filings, financial metrics),
the LLM provider's error mapping, the ProPublica client's response handling
(including filing retrieval), identity resolution, the intake agent, filing
selection, Form 990 parsing, the financial ratio calculator, and the full
seven-node LangGraph workflow.

To also run the live tests (real, minimal-cost network calls):

```bash
RUN_LIVE_LLM_TEST=true pytest -m live_llm                    # real Claude call
RUN_LIVE_INTEGRATION_TESTS=true pytest -m live_integration   # real ProPublica calls
```

## Future Phases

- **Phase 5** — News Investigation (recent controversy/risk search)
- **Phase 6** — Critic (AI evaluation of evidence quality)
- **Phase 7** — Agentic Retry (broader search when evidence is insufficient)
- **Phase 8** — Verdict (confidence-aware final due-diligence output)
- **Phase 9** — Advanced UI (full investigation dashboard, live agent trace)
- **Phase 10** — LangSmith (tracing/observability)
- **Phase 11** — MCP (Model Context Protocol tool integrations)
- **Phase 12** — Production hardening (rate limiting, auth, deployment)
