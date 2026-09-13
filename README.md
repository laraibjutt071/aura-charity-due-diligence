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

## Phase 1 & 2 Scope

**Phase 1** built the foundation: project structure, configuration, FastAPI,
Streamlit shell, Anthropic Claude integration, a minimal LangGraph, logging,
error handling, Docker, and tests.

**Phase 2** adds real **Charity Identification & Verification**: a
Claude-backed intake agent turns a natural-language request into a
structured search query, a real ProPublica Nonprofit Explorer API client
looks up candidate organizations, and a deterministic identity-resolution
step decides whether AURA can verify a single organization, must flag
multiple ambiguous matches, or found nothing. No filings, financial
metrics, news search, critic, retry loop, or donation verdict exist yet —
those are Phase 3+.

- Natural-language → structured `CharitySearchQuery` (Claude + deterministic EIN regex)
- Real ProPublica Nonprofit Explorer API client (`app/services/propublica_client.py`)
- Deterministic, explainable identity resolution (EIN match → name/state similarity → confidence)
- LangGraph: `intake → charity_lookup → resolve_identity`, with conditional routing on identity status
- `POST /api/v1/charities/identify` FastAPI endpoint
- Streamlit chatbot wired to the real workflow, with live per-node investigation progress
- Test suite (mocked by default; optional live ProPublica + live Claude tests)

## Architecture

```
User
  │
  ▼
Streamlit UI  (ui/streamlit_app.py)  ───┐
  │                                     │ (in-process, same as FastAPI route)
  ▼                                     ▼
FastAPI       (app/main.py, app/api/routes/)
  │
  ▼
LangGraph     (app/agents/graph.py)
  │  intake ──▶ charity_lookup ──▶ resolve_identity
  │     │              │                  │
  ▼     ▼              ▼                  ▼
Anthropic Claude   ProPublica API   Identity Resolution
(app/llm/)         (app/services/   (app/services/
                    propublica_     identity_resolution.py -
                    client.py)      deterministic, no LLM)
```

The Streamlit UI calls the LangGraph workflow directly in-process (same
pattern established in Phase 1) rather than over HTTP, so the demo doesn't
require a separate FastAPI process running; the FastAPI service independently
exposes the same workflow at `POST /api/v1/charities/identify` for
programmatic/API consumers. Both paths share the exact same graph, agents,
and services — no logic is duplicated between them.

The LLM layer is abstracted behind `app.llm.provider.LLMProvider` so the rest
of the app never depends on the Anthropic SDK directly — `AnthropicProvider`
is the only concrete implementation, and it is the sole LLM backend for AURA.
No other LLM vendor is used anywhere in this project. Identity resolution
(deciding whether a match is verified/ambiguous/not_found) is **deterministic
Python, not an LLM call** — every confidence score is explainable and
reproducible.

## Project Structure

```
app/
  main.py                     FastAPI entrypoint
  api/routes/health.py        GET /health, GET /health/llm
  api/routes/charities.py     POST /api/v1/charities/identify
  core/config.py              Centralized settings (pydantic-settings)
  core/logging.py             Structured logging setup
  core/errors.py              Error hierarchy + FastAPI exception handlers
  llm/provider.py             LLMProvider abstract interface
  llm/anthropic_provider.py   Claude implementation
  agents/graph.py             LangGraph state + intake/lookup/resolve nodes
  agents/intake.py            Claude-backed NL -> CharitySearchQuery agent
  services/propublica_client.py     Real ProPublica Nonprofit Explorer API client
  services/identity_resolution.py   Deterministic candidate matching + confidence
  schemas/common.py           Shared Pydantic response models
  schemas/charity.py          CharitySearchQuery, OrganizationCandidate, etc.
ui/
  streamlit_app.py            Streamlit entrypoint
  components/                 Header, chat input, empty state, activity,
                               result card, error states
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
| POST | `/api/v1/charities/identify` | Run the Phase 2 identification workflow on a natural-language query. |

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
FastAPI routes (health + charity identification), the LLM provider's error
mapping, the ProPublica client's response handling, identity resolution, the
intake agent, and the full LangGraph workflow.

To also run the live tests (real, minimal-cost network calls):

```bash
RUN_LIVE_LLM_TEST=true pytest -m live_llm                    # real Claude call
RUN_LIVE_INTEGRATION_TESTS=true pytest -m live_integration   # real ProPublica calls
```

## Future Phases

- **Phase 3** — Filing Intelligence (real IRS/nonprofit filing retrieval)
- **Phase 4** — Financial Health (deterministic Python metric calculations)
- **Phase 5** — News Investigation (recent controversy/risk search)
- **Phase 6** — Critic (AI evaluation of evidence quality)
- **Phase 7** — Agentic Retry (broader search when evidence is insufficient)
- **Phase 8** — Verdict (confidence-aware final due-diligence output)
- **Phase 9** — Advanced UI (full investigation dashboard, live agent trace)
- **Phase 10** — LangSmith (tracing/observability)
- **Phase 11** — MCP (Model Context Protocol tool integrations)
- **Phase 12** — Production hardening (rate limiting, auth, deployment)
