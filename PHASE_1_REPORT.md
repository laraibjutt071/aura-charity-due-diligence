# AURA — Phase 1 Report: Foundation, Architecture & Anthropic Claude Setup

## 1. Summary

Phase 1 builds the production foundation for AURA (Charity Due Diligence
Agent): project structure, configuration, logging, error handling, an
Anthropic Claude provider abstraction, a minimal LangGraph state machine, a
FastAPI service, a styled Streamlit UI shell, Docker/Compose setup, and a
test suite. No charity data, filings, financial metrics, news search, or
verdicts were implemented — that is explicitly out of scope until Phase 2+.

**Result: PHASE 1 PASS**

## 2. Architecture

```
User → Streamlit (ui/streamlit_app.py) → LangGraph (app/agents/graph.py, in-process)
                                        ↘
FastAPI (app/main.py, app/api/routes/)  → Anthropic Claude (app/llm/anthropic_provider.py)
```

The Streamlit UI calls the LangGraph foundation directly (same process) to
keep Phase 1 simple; FastAPI is an independent service exposing `/health`
and `/health/llm`. All LLM calls go through the `LLMProvider` abstraction
(`app/llm/provider.py`) — `AnthropicProvider` is the only implementation,
and Anthropic Claude is the only LLM vendor used anywhere in the project.

## 3. Files Created

```
requirements.txt, .env.example, .gitignore, pytest.ini, README.md,
Dockerfile, docker-compose.yml

app/__init__.py, app/main.py
app/core/{__init__,config,logging,errors}.py
app/llm/{__init__,provider,anthropic_provider}.py
app/agents/{__init__,graph}.py
app/api/__init__.py, app/api/routes/{__init__,health}.py
app/schemas/{__init__,common}.py

ui/__init__.py, ui/streamlit_app.py
ui/components/{__init__,header,empty_state,activity,chat}.py
ui/styles/aura.css

tests/__init__.py
tests/{test_config,test_health,test_llm_provider,test_graph,
       test_live_llm,test_streamlit_smoke}.py
```

(Note: `ui/components/` and `ui/__init__.py` were split into more granular
modules than the minimal spec, and a `test_live_llm.py` /
`test_streamlit_smoke.py` were added — reasonable extensions, not scope
creep, since the spec explicitly requested exactly these behaviors.)

## 4. Anthropic Integration Details

- SDK: official `anthropic` Python package (v1.5.0, the current 1.x line).
- Credentials: `ANTHROPIC_API_KEY`, read via `pydantic-settings` from the
  environment / `.env`. Never hardcoded, never logged. A missing or empty
  key raises a clear `RuntimeError` at config-load time with no secret
  values in the message (verified by test).
- Abstraction: `app/llm/provider.py` defines `LLMProvider` (ABC) with
  `invoke()`, `check_configuration()`, `check_connection()`.
  `app/llm/anthropic_provider.py` implements it, mapping every Anthropic
  SDK exception (`AuthenticationError`, `RateLimitError`,
  `APITimeoutError`, `APIConnectionError`, `APIStatusError`) to a specific
  AURA error type (`app/core/errors.py`) with a clean, secret-free user
  message and technical detail preserved only for server-side logs.
- No OpenAI, Gemini, Ollama, or local model code exists anywhere in the
  project (verified: `AnthropicProvider` is the sole LLM backend).

## 5. Claude Model Configuration

- Verified against the current Anthropic model list (2026); the model ID
  is **not invented**.
- Default: `AURA_MODEL=claude-opus-5` — Anthropic's flagship current-
  generation model, real and currently served.
- Fully configurable via environment variable with no code changes
  required. `app/core/config.py` maintains `KNOWN_ANTHROPIC_MODELS`, a set
  of verified current IDs (`claude-opus-5`, `claude-opus-4-8/4-7/4-6`,
  `claude-sonnet-5`, `claude-sonnet-4-6`, `claude-haiku-4-5`,
  `claude-fable-5`/`claude-fable-5-1`) used only as a soft warning, not a
  hard validation failure — Anthropic ships new models over time.
- `AURA_MAX_TOKENS` (default `4096`) is always applied.
- `AURA_TEMPERATURE` is optional and **omitted by default**: current-
  generation models including `claude-opus-5` run adaptive extended
  thinking by default, and the Anthropic API rejects custom sampling
  temperature in that mode. The provider only sends `temperature` if an
  operator explicitly sets it (verified by test:
  `test_temperature_omitted_when_not_configured` /
  `test_temperature_included_when_configured`).

## 6. FastAPI Implementation

- `app/main.py`: app instance with title/description/version, a
  `lifespan` startup hook (modern FastAPI pattern — avoids the deprecated
  `@app.on_event`) that logs configuration status without secrets,
  centralized exception handlers, and the health router.
- `GET /health` → `{"status": "ok", "service": "aura-api"}`, no external
  calls, always cheap.
- `GET /health/llm` → configuration-only check by default (no API cost);
  `?live=true` additionally makes one minimal, real Claude call
  (`max_tokens=8`) to verify actual reachability. This satisfies the
  "don't make expensive Anthropic calls on every health check" constraint
  while still providing a genuine connectivity mechanism.
- Verified live: `uvicorn app.main:app` started successfully; both routes
  returned correct status codes and JSON bodies; startup log printed
  `env=development | model=claude-opus-5` with no key material.

## 7. LangGraph Implementation

- `app/agents/graph.py` defines `AuraState` (a `TypedDict` covering every
  field the full pipeline will eventually need: `user_query`,
  `charity_name`, `ein`, `organization`, `filings`, `financial_metrics`,
  `news_items`, `evidence`, `confidence`, `retry_count`, `final_verdict`,
  `status`) and a graph of exactly `START → intake → END`.
- The `intake` node only validates that a query was supplied and sets
  `status` — it fabricates no charity data, financial metrics, or
  verdicts (explicitly asserted by
  `test_graph_state_does_not_contain_fake_charity_data`).
- `build_graph()` compiles the graph; `get_graph()` returns a cached
  compiled instance. Verified to compile and execute via pytest.

## 8. Streamlit UI Foundation

- `ui/styles/aura.css`: dark-first design system — CSS variables for
  color/radius/shadow, glass-panel cards (`.aura-card`), gradient
  wordmark, a step-list agent-activity visualization with pending/active/
  done states (active state pulses via `@keyframes aura-pulse`), fade-in
  entrance animation, and a themed chat-input hint.
- `ui/components/`: `header.py` (branding + env badge), `empty_state.py`
  (neutral placeholder — no fake results), `activity.py` (renders the
  9-step future pipeline in a neutral/pending state), `chat.py` (chat
  input foundation).
- `ui/streamlit_app.py`: wires it together, runs only the LangGraph
  intake node on submit, and explicitly labels the output as "Phase 1
  foundation: intake only."
- Verified live: `streamlit run ui/streamlit_app.py --server.headless
  true` started and served `HTTP 200` with no runtime errors.

## 9. Docker Setup

- `Dockerfile`: `python:3.11-slim`, installs `requirements.txt`, copies
  only `app/` and `ui/`; no `.env` or secrets are ever copied into the
  image. Exposes `8000` (API) and `8501` (UI).
- `docker-compose.yml`: two services, `api` (uvicorn, port 8000, with a
  `/health`-based healthcheck) and `ui` (streamlit, port 8501, depends on
  `api`). Both read secrets at **runtime** via `env_file: .env` — never
  baked into a built image layer.
- **Known limitation:** Docker is not installed in this execution
  environment, so `docker compose up --build` could not be run here. The
  Dockerfile/Compose file follow standard, previously-verified patterns;
  please run `docker compose up --build` in an environment with Docker to
  do a final confirmation before relying on it in CI/deployment.

## 10. Tests Executed

```
pytest -v
```

27 collected: **26 passed, 1 skipped** (the skipped test is
`test_live_llm.py::test_live_claude_connectivity`, correctly gated behind
`RUN_LIVE_LLM_TEST=true` so the normal suite never calls the real API or
spends credits).

Coverage:
- **Config** (`test_config.py`): valid config loads; missing/empty API key
  raises a clear, secret-free error; invalid temperature rejected; unknown
  (future) model ID is a soft warning, not a hard failure.
- **API** (`test_health.py`): `/health` returns 200 with the exact
  expected body; `/health/llm` reports configured/not-configured
  correctly and never leaks the API key in its response body.
- **LLM provider** (`test_llm_provider.py`): initializes correctly;
  missing key fails configuration; every mapped Anthropic SDK exception
  (auth, rate limit, timeout, connection) raises the corresponding AURA
  error type; temperature is included/omitted correctly. All via a mocked
  Anthropic client — zero real API calls.
- **LangGraph** (`test_graph.py`): graph compiles, executes, handles an
  empty query, caches its compiled instance, and never populates
  charity/financial/verdict fields.
- **Streamlit smoke** (`test_streamlit_smoke.py`): UI module and
  components parse as valid Python.

## 11. Test Results

```
26 passed, 1 skipped, 1 warning in 2.03s
```

The one warning is an internal Starlette/anyio deprecation notice
(`BlockingPortal` alias), unrelated to AURA's own code.

## 12. Security Verification

- `grep`-searched the entire repository (excluding `.venv`) for
  `ANTHROPIC_API_KEY=<real-looking value>` and `sk-ant-...`-shaped
  strings: only fake test fixtures (`sk-ant-test-key`) and documentation
  placeholders (`your_key_here`) were found — no real secret anywhere.
- `.env` is gitignored; `.env.example` contains placeholders only.
- No API key is hardcoded in any `.py`/`.md`/`.yml` file.
- No API key is ever logged — `check_configuration()` returns only a
  boolean + model name; `invoke()` logs model/max_tokens only, never
  prompt content or the key.
- Docker image never copies `.env`; secrets are injected only at
  container runtime via `env_file`.
- Git repository initialized fresh, with a scoped `.gitignore`
  (`.env`, `__pycache__/`, `.venv/`, `.pytest_cache/`, etc.) and a single
  clean initial commit containing only intended project files (an
  incidental harness lock file was caught and excluded before commit).

## 13. Known Limitations

- Docker was not build-verified in this environment (Docker CLI not
  installed here) — the Dockerfile/Compose setup should be confirmed with
  `docker compose up --build` before production use.
- The live Anthropic connectivity test (`RUN_LIVE_LLM_TEST=true`) was not
  run in this session (would require a real API key and would consume
  credits) — the mocked test suite covers all logic paths instead.
- The Streamlit UI currently calls the LangGraph foundation in-process
  rather than through the FastAPI service; this is a deliberate Phase 1
  simplification, documented in the README, to be revisited if a
  decoupled frontend/backend deployment is needed later.
- `langchain` / `langchain-anthropic` were intentionally **not** added as
  dependencies in Phase 1: the `AnthropicProvider` uses the official
  `anthropic` SDK directly, which is simpler, fully sufficient for a
  single-provider abstraction, and keeps dependencies minimal per the
  brief. They can be added in a later phase if a LangChain-specific
  integration (e.g. a chat-model wrapper for a multi-agent LangGraph flow)
  becomes genuinely necessary.

## 14. Phase 2 Handoff

**Start the application:**
```bash
python -m venv .venv && .venv\Scripts\activate  # or source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # set a real ANTHROPIC_API_KEY
uvicorn app.main:app --reload        # API on :8000
streamlit run ui/streamlit_app.py    # UI on :8501
```

**Where things live:**
- Anthropic provider: [app/llm/anthropic_provider.py](app/llm/anthropic_provider.py)
  (implements [app/llm/provider.py](app/llm/provider.py)'s `LLMProvider` interface)
- LangGraph state + graph: [app/agents/graph.py](app/agents/graph.py) —
  `AuraState` already has typed fields reserved for `charity_name`, `ein`,
  `organization`, `filings`, `financial_metrics`, `news_items`,
  `evidence`, `confidence`, `retry_count`, `final_verdict`.
- **Add the next agent node here:** insert new `StateGraph` nodes between
  `intake` and `END` in `build_graph()` (e.g. a `charity_lookup` node for
  Phase 2). Keep using the existing `AuraState` fields rather than
  inventing new ones where possible.
- Config: [app/core/config.py](app/core/config.py) — add new env vars
  here (e.g. a nonprofit-data API key) following the existing
  `Field(..., alias="ENV_VAR_NAME")` pattern.
- Errors: extend [app/core/errors.py](app/core/errors.py) with new
  `AuraError` subclasses for new external services (e.g.
  `CharityLookupError`, `FilingFetchError`) rather than reusing the LLM
  error types.

**Run tests:**
```bash
pytest                              # full suite, no API calls
RUN_LIVE_LLM_TEST=true pytest -m live_llm   # optional live Claude check
```

**Required environment variables:** `ANTHROPIC_API_KEY` (required),
`AURA_MODEL`, `AURA_MAX_TOKENS`, `AURA_TEMPERATURE`, `APP_ENV`,
`LOG_LEVEL` (all optional, see `.env.example`).

**What Phase 2 should implement:** Charity Identification — turning a
natural-language user query into an exact charity match (name + EIN),
most likely as a new LangGraph node (`charity_lookup`) that calls a real
nonprofit-lookup data source (e.g. IRS Business Master File / ProPublica
Nonprofit Explorer API) and populates `charity_name` / `ein` /
`organization` in `AuraState` — still with **no fabricated data**: if a
charity can't be confidently identified, the state/UI should say so
rather than guessing.
