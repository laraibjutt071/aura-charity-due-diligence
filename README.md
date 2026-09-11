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

## Phase 1 Scope

This phase builds the **foundation only** — no charity data, no filings, no
financial metrics, no news search, and no verdicts. Everything here is
infrastructure that later phases build on:

- Project structure and configuration system
- FastAPI application with health endpoints
- Streamlit UI foundation with AURA's visual design system
- Anthropic Claude integration (provider abstraction + connectivity check)
- Minimal LangGraph foundation (state schema + a single intake node)
- Centralized logging and error handling
- Docker/Compose setup
- Test suite (mocked — no API credits consumed by default)

## Architecture

```
User
  │
  ▼
Streamlit UI  (ui/streamlit_app.py)
  │
  ▼
FastAPI       (app/main.py, app/api/routes/)
  │
  ▼
LangGraph     (app/agents/graph.py)
  │
  ▼
Anthropic Claude  (app/llm/anthropic_provider.py)
```

The Streamlit UI currently talks directly to the LangGraph foundation in the
same process (no HTTP round-trip yet) to keep Phase 1 simple; the FastAPI
service is fully independent and exposes `/health` and `/health/llm`. Later
phases can route the UI through the API if a separate frontend/backend
deployment is needed.

The LLM layer is abstracted behind `app.llm.provider.LLMProvider` so the rest
of the app never depends on the Anthropic SDK directly — `AnthropicProvider`
is the only concrete implementation, and it is the sole LLM backend for AURA.
No other LLM vendor is used anywhere in this project.

## Project Structure

```
app/
  main.py                  FastAPI entrypoint
  api/routes/health.py     GET /health, GET /health/llm
  core/config.py           Centralized settings (pydantic-settings)
  core/logging.py          Structured logging setup
  core/errors.py           Error hierarchy + FastAPI exception handlers
  llm/provider.py          LLMProvider abstract interface
  llm/anthropic_provider.py  Claude implementation
  agents/graph.py          LangGraph state + Phase 1 graph
  schemas/common.py        Shared Pydantic response models
ui/
  streamlit_app.py         Streamlit entrypoint
  components/              Header, chat input, empty state, agent activity
  styles/aura.css          AURA design system
tests/                     pytest suite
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
| `RUN_LIVE_LLM_TEST` | No | `false` | Set `true` to enable the one live Anthropic test. |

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

## Run Locally

```bash
# FastAPI (from repo root, with venv active)
uvicorn app.main:app --reload
# -> http://localhost:8000/health
# -> http://localhost:8000/health/llm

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

By default, all tests run against a **mocked** Anthropic client — no network
calls, no API credits consumed. This covers configuration, the FastAPI health
routes, the LLM provider's error mapping, and the LangGraph foundation.

To also run the one **live** connectivity test (makes a real, minimal-cost
call to Claude):

```bash
RUN_LIVE_LLM_TEST=true pytest -m live_llm
```

## Future Phases

- **Phase 2** — Charity Identification (natural-language → exact charity/EIN)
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
