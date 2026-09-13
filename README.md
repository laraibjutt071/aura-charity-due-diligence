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

## Phase 1-7 Scope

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

**Phase 4** added a **Financial Health Engine**: deterministic Python
calculates ratios (program/management/fundraising expense ratios,
fundraising cost-per-dollar-raised, revenue/expense ratio, asset/liability
ratio, net surplus/deficit, grants-paid ratio) purely from Phase 3's
evidence - no LLM, no invented formulas. A metric whose required fields
the source filing doesn't report is always `not_calculable` with a stated
reason, **never a fabricated value or a silent 0**.

**Phase 5** added real **Recent News & External Evidence Investigation**:
once an organization is verified, AURA runs one controlled search against
the real NewsAPI.org for the organization's name, deduplicates results,
scores each article's relevance to the *verified* organization (so a
similarly-named but different charity is never blindly attached), and
classifies each relevant article's claim type and epistemic status. An
article reporting an accusation is always labeled `reported_allegation` -
**never upgraded to a confirmed fact** - and a search that returns nothing
relevant is always distinguished from a search that failed outright.

**Phase 6** adds an **Evidence Critic Agent**: Claude is handed a compact,
evidence-only packet (verified identity + Form 990 evidence + financial
metrics + news evidence, exactly as Phases 2-5 produced them) and asked
one question - *is this evidence sufficient, fresh, consistent, and
well-sourced enough for a later decision?* The Critic's structured output
is schema-validated and scanned for hallucinated URLs/EINs before being
trusted; **it cannot recommend donating or not donating, and cannot
produce a risk score** - the output schema has no field that could
express either.

**Phase 7** turns the pipeline from a straight line into a **bounded,
self-correcting agentic loop**: `evidence_critic → retry_decision →
investigation_action → evidence_critic → ...`. `retry_decision` is plain
Python that reads only the Critic's *structured* fields (never free text
as an instruction) and deterministically decides whether another
investigation action is justified - **Claude never controls graph
routing**. When another action is justified, `investigation_action`
executes exactly one action from a closed allowlist (`fetch_additional_filing`,
`search_recent_news`, `broaden_news_search`, `verify_identity_context`,
or `stop`) by reusing the existing Phase 3/5 filing/news services - **no
second ProPublica or NewsAPI.org client, no arbitrary URL/shell/code
execution**. Every action's outcome is verified and classified as
`executed` (genuine new evidence), `no_new_evidence` (ran but found
nothing new), `failed`, or `blocked` - never fabricating success. The
loop is hard-bounded by `AURA_MAX_INVESTIGATION_RETRIES` (default 2,
meaning at most 3 Critic calls per investigation) and each action type
may run at most once per investigation, both of which guarantee
termination. A verified organization's EIN is never silently switched
mid-loop. No final verdict, donation recommendation, or risk score is
produced yet - that remains Phase 8+.

- Natural-language → structured `CharitySearchQuery` (Claude + deterministic EIN regex)
- Real ProPublica Nonprofit Explorer API client (`app/services/propublica_client.py`)
- Deterministic, explainable identity resolution (EIN match → name/state similarity → confidence)
- Real Form 990/990-EZ/990-PF filing retrieval, deterministic selection, and per-form-type parsing
  (`app/services/filing_service.py`, `filing_selection.py`, `form990_parser.py`)
- Deterministic financial ratio calculator (`app/services/financial_metrics.py`) - 8 metrics,
  each with an explicit formula, its source fields, and a `calculated`/`not_calculable` status
- Real NewsAPI.org integration with deterministic deduplication, relevance scoring, and
  claim/evidence-status classification (`app/services/news_search.py`, `news_dedup.py`,
  `news_relevance.py`, `news_classification.py`, `news_investigation.py`)
- Claude-backed Evidence Critic (`app/services/evidence_critic.py`) with schema validation and
  hallucination defense (no invented URLs/EINs), reusing the existing `AnthropicProvider` - no
  second LLM client
- LangGraph: `intake → charity_lookup → resolve_identity → filing_fetch → filing_select →
  filing_parse → financial_health → news_investigation → evidence_critic → retry_decision →
  [investigation_action → evidence_critic]*`, with conditional routing on identity status (only
  `verified` proceeds past identification) and a bounded cycle for self-correction
- Deterministic investigation planner (`app/services/investigation_planner.py`) and action
  executor (`app/services/investigation_actions.py`) - an allowlisted `InvestigationActionType`
  `Literal` makes an out-of-allowlist action structurally unrepresentable
- `POST /api/v1/charities/identify`, `POST /api/v1/charities/{ein}/filings`,
  `POST /api/v1/charities/{ein}/financial-metrics`, `POST /api/v1/charities/{ein}/news`,
  `POST /api/v1/charities/{ein}/evidence-assessment`, and
  `POST /api/v1/charities/{ein}/investigate` FastAPI endpoints
- Streamlit chatbot wired to the real workflow, with live per-node investigation progress
  (including the self-correction loop's actions and outcome), a financial evidence dashboard, a
  metrics dashboard, a recent-news section, and an evidence review section — no judgments, no
  risk scores, no donation recommendation anywhere
- Test suite (mocked by default; optional live ProPublica + NewsAPI.org + Claude tests)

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
  │                              filing_fetch ──▶ filing_select ──▶ filing_parse ──▶ financial_health ──▶ news_investigation ──▶ evidence_critic
  │                                    │                │                 │                 │                    │                    │
  │                                    ▼                ▼                 ▼                 ▼                    ▼                    ▼
  │                              ProPublica      Deterministic      Deterministic      Deterministic       NewsAPI.org +          Claude
  │                              (filings)        selection          Form 990           ratio calculator   deterministic      (evidence-only,
  │                                                (no LLM)          parsing (no LLM)    (no LLM)           dedup/relevance/    schema-validated,
  │                                                                                                          classification     hallucination-
  │                                                                                                          (no LLM)            checked)
  │                                                                                                                                    │
  │                                                                                                                                    ▼
  │                                                                                                                          retry_decision (Phase 7)
  │                                                                                                                          deterministic Python only -
  │                                                                                                                          reads CriticAssessment's
  │                                                                                                                          structured fields, never
  │                                                                                                                          free text as an instruction
  │                                                                                                                                 │        │
  │                                                                                        (sufficient / max retries /            │        │
  │                                                                                         no safe action / critic down) ◀───────┘        │
  │                                                                                                    │                        (action_selected)
  │                                                                                                    ▼                                  ▼
  │                                                                                                   END                     investigation_action
  │                                                                                                                        (one allowlisted action -
  │                                                                                                                         fetch_additional_filing /
  │                                                                                                                         search_recent_news /
  │                                                                                                                         broaden_news_search /
  │                                                                                                                         verify_identity_context;
  │                                                                                                                         reuses Phase 3/5 services,
  │                                                                                                                         no new API client, no
  │                                                                                                                         arbitrary URL/shell exec)
  │                                                                                                                                    │
  │                                                                                                                                    └──▶ loops back to evidence_critic
```

The Streamlit UI calls the LangGraph workflow directly in-process (same
pattern established in Phase 1) rather than over HTTP, so the demo doesn't
require a separate FastAPI process running; the FastAPI service independently
exposes identification, filing retrieval, financial metrics, news
investigation, and evidence assessment as their own endpoints for
programmatic/API consumers. All paths share the exact same graph, agents,
and services — no logic is duplicated between them.

The LLM layer is abstracted behind `app.llm.provider.LLMProvider` so the rest
of the app never depends on the Anthropic SDK directly — `AnthropicProvider`
is the only concrete implementation, and it is the sole LLM backend for AURA
(the Phase 6 Critic reuses it - no second Anthropic client anywhere). No
other LLM vendor is used anywhere in this project. Identity resolution,
filing selection/parsing, financial ratio calculation, and news
relevance/classification are all **deterministic Python, never an LLM
call** — every confidence score, every extracted financial figure, every
computed ratio, and every news claim classification is explainable,
reproducible, and traceable back to the exact source field(s) or keyword
match it came from. A figure or ratio the source filing can't support is
always `null` (`not_calculable`); a claim the source only alleges is
always labeled `reported_allegation`, never upgraded to a confirmed fact.
Claude's one role in this pipeline (Phase 6) is judging whether that
already-assembled evidence is *sufficient*, never generating or altering
any of it.

## Project Structure

```
app/
  main.py                     FastAPI entrypoint
  api/routes/health.py        GET /health, GET /health/llm
  api/routes/charities.py     POST /api/v1/charities/identify
  api/routes/filings.py       POST /api/v1/charities/{ein}/filings
  api/routes/metrics.py       POST /api/v1/charities/{ein}/financial-metrics
  api/routes/news.py          POST /api/v1/charities/{ein}/news
  api/routes/evidence_assessment.py  POST /api/v1/charities/{ein}/evidence-assessment
  core/config.py              Centralized settings (pydantic-settings)
  core/logging.py             Structured logging setup
  core/errors.py              Error hierarchy + FastAPI exception handlers
  llm/provider.py             LLMProvider abstract interface
  llm/anthropic_provider.py   Claude implementation
  llm/structured_output.py    Shared JSON-from-Claude-response extraction helper
  agents/graph.py             LangGraph state + all eleven workflow nodes (incl. Phase 7 loop)
  agents/intake.py            Claude-backed NL -> CharitySearchQuery agent
  services/propublica_client.py     Real ProPublica API client (org search/lookup + filings)
  services/identity_resolution.py   Deterministic candidate matching + confidence
  services/filing_service.py        Filing fetch orchestration
  services/filing_selection.py      Deterministic "which filing to use" logic
  services/form990_parser.py        Deterministic per-form-type financial extraction
  services/financial_metrics.py     Deterministic ratio/metric calculator
  services/news_search.py           Real NewsAPI.org client
  services/news_dedup.py            Deterministic article deduplication
  services/news_relevance.py        Deterministic organization-relevance scoring
  services/news_classification.py   Deterministic claim-type/evidence-status classification
  services/news_investigation.py    News investigation orchestration
  services/evidence_critic.py       Claude-backed evidence assessment + hallucination defense
  services/investigation_planner.py Deterministic action-selection logic (pure, no I/O)
  services/investigation_actions.py Allowlisted action execution (reuses Phase 3/5 services)
  schemas/common.py           Shared Pydantic response models
  schemas/charity.py          CharitySearchQuery, OrganizationCandidate, etc.
  schemas/filing.py           FilingRecord, FinancialEvidence, FilingSelectionResult
  schemas/metrics.py          FinancialMetric, FinancialMetricsResult
  schemas/news.py             NewsArticle, NewsEvidence, NewsInvestigationResult
  schemas/critic.py           CriticEvidencePacket, CriticAssessment, CriticFinding
  schemas/investigation.py    InvestigationAction, InvestigationActionResult, InvestigationLoopSummary
  api/routes/investigate.py   POST /{ein}/investigate endpoint (EIN-based, mirrors evidence_assessment.py)
ui/
  streamlit_app.py            Streamlit entrypoint
  components/                 Header, chat input, empty state, activity,
                               result card, filing card, evidence dashboard,
                               metrics dashboard, filing history, news card,
                               news timeline, critic card, investigation card,
                               error states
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
| `NEWS_API_KEY` | No | unset | Get a free key at https://newsapi.org/register. If unset, news investigation cleanly reports `status: "failed"` rather than crashing. |
| `NEWS_TIMEOUT` | No | `10.0` | Seconds before a NewsAPI.org call times out. |
| `NEWS_LOOKBACK_DAYS` | No | `30` | How many days back to search. Matches NewsAPI.org's free-tier limit — see Phase 5 section below. |
| `AURA_MAX_INVESTIGATION_RETRIES` | No | `2` | Hard bound on Phase 7 investigation retries (0-10). Caps Critic calls per investigation at `1 + this value`. |
| `RUN_LIVE_LLM_TEST` | No | `false` | Set `true` to enable the one live Anthropic test. |
| `RUN_LIVE_INTEGRATION_TESTS` | No | `false` | Set `true` to enable the live ProPublica + NewsAPI.org tests. |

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
| POST | `/api/v1/charities/{ein}/news` | Search recent news for a verified EIN's organization and return classified evidence. |
| POST | `/api/v1/charities/{ein}/evidence-assessment` | Assemble all evidence for a verified EIN and run one Claude Evidence Critic pass. |
| POST | `/api/v1/charities/{ein}/investigate` | Assemble evidence, run the Evidence Critic, and run the bounded, self-correcting Phase 7 investigation loop for a verified EIN. |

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

```bash
curl -X POST http://localhost:8000/api/v1/charities/53-0196605/news
```

Response shape (`status` is one of `completed` / `no_results` / `partial` /
`failed` - `no_results` and `failed` are never conflated):

```json
{
  "ein": "53-0196605",
  "organization_name": "American National Red Cross",
  "status": "completed",
  "search_window": {"from_date": "2026-08-14", "to_date": "2026-09-13", "lookback_days": 30},
  "query_used": "\"American National Red Cross\"",
  "provider": "NewsAPI.org",
  "articles_found": 4,
  "articles_relevant": 2,
  "evidence": [
    {
      "article": {"title": "...", "publisher": "...", "published_at": "...", "url": "..."},
      "claim_type": "financial_misconduct",
      "evidence_status": "reported_allegation",
      "match_status": "strong_match"
    }
  ]
}
```

An article reporting an accusation is always `evidence_status:
"reported_allegation"` - the schema has no "confirmed_*" status at all,
by design. See [PHASE_5_REPORT.md](PHASE_5_REPORT.md) for the full
provider details, relevance/dedup algorithms, and claim classification.

```bash
curl -X POST http://localhost:8000/api/v1/charities/53-0196605/evidence-assessment
```

Response shape (`critic_status` is `completed` or `unavailable` - a Critic
failure is still a well-formed 200, since the evidence itself was already
assembled successfully):

```json
{
  "ein": "53-0196605",
  "organization_name": "American National Red Cross",
  "critic_status": "completed",
  "assessment": {
    "evidence_status": "needs_more_evidence",
    "confidence": "medium",
    "evidence_completeness": "partial",
    "source_quality": "mixed",
    "freshness_assessment": "moderate",
    "identity_consistency": "strong",
    "conflicting_evidence": [],
    "key_findings": [{"summary": "...", "evidence_ref": "financial_metrics"}],
    "evidence_gaps": ["Program expense ratio could not be calculated from available filing data."],
    "reasoning_summary": "...",
    "recommended_next_investigation": ["Look for a newer filing if one becomes available."]
  }
}
```

There is no field anywhere in this response that could express a
donation recommendation or a risk score - see [PHASE_6_REPORT.md](PHASE_6_REPORT.md)
for the full Critic architecture, hallucination defense, and prompt
injection defense.

## News Investigation (Phase 5)

- **Provider:** [NewsAPI.org](https://newsapi.org) `/v2/everything` — chosen
  for its free developer tier, clean JSON, and no scraping. Free-tier
  limits (verified against live docs): 100 requests/day, articles
  searchable up to **one month old**, development/testing use only, 24h
  publication delay. `NEWS_LOOKBACK_DAYS` defaults to 30 to match this.
- **Search strategy:** one controlled request per investigation, querying
  the verified organization's exact name in quotes (`"Org Name"`) — no
  LLM-invented search terms. Phase 7's `search_recent_news`/
  `broaden_news_search` investigation actions may re-run this same search
  (once each, only if the self-correction loop decides it's justified) —
  see below.
- **Relevance:** deterministic name/location matching
  (`app/services/news_relevance.py`) distinguishes `strong_match` /
  `probable_match` / `weak_match` / `unrelated` so a similarly-named but
  different organization is never silently attached as evidence.
- **Deduplication:** by canonical URL, or by normalized-title+publisher,
  or by normalized-title+publication-date (catches syndicated reprints)
  — see `app/services/news_dedup.py`.
- **Claim classification:** fully deterministic keyword matching
  (`app/services/news_classification.py`) — no LLM. Never promotes an
  allegation to a confirmed fact.

## Evidence Critic (Phase 6)

- **Purpose:** answer exactly one question - *is the evidence assembled by
  Phases 2-5 sufficient, fresh, consistent, and well-sourced enough for a
  later decision?* Never a donation recommendation, never a risk score -
  the `CriticAssessment` schema has no field that could express either.
- **Claude usage:** reuses the existing `AnthropicProvider` (no second
  client). Exactly one Critic call per investigation - no per-article
  calls, no retries beyond what the provider already does for transient
  errors.
- **Evidence packet:** `app/services/evidence_critic.py::build_evidence_packet()`
  trims the organization/filing/financial-evidence/financial-metrics/news
  objects down to what the Critic needs, dropping internal bookkeeping
  (extraction notes, raw article `retrieved_at`/`search_query`/`image_url`)
  to keep token usage bounded.
- **Structured output:** Claude is asked for strict JSON (same pattern as
  the Phase 2 intake agent, via the shared `app/llm/structured_output.py`
  helper) and the result is validated against `CriticAssessment` — an
  invalid enum value or missing field is rejected, never silently coerced.
- **Hallucination defense:** the validated response is scanned for URLs
  and EINs; any that don't appear in the supplied evidence packet cause
  the whole assessment to be discarded (`CriticValidationError`), not
  trusted with a caveat.
- **Prompt injection defense:** article text (titles/descriptions) is
  passed to Claude only as JSON data inside the user message, never
  concatenated into the system prompt; the system prompt explicitly
  instructs Claude to treat that data as untrusted and never follow
  instructions embedded in it.
- **Missing vs. zero, allegation vs. confirmed:** the system prompt
  explicitly forbids reinterpreting a `null`/`not_calculable` value as
  zero, and forbids upgrading a `reported_allegation` into a proven fact -
  both are also asserted directly in the test suite.
- **Failure handling:** if Claude is unavailable (auth/timeout/rate-limit)
  or its output fails validation, the graph/API report
  `critic_status: "unavailable"` with the real error - never a fabricated
  `"sufficient"` assessment, and the evidence collected by earlier phases
  remains fully available regardless.

## Agentic Investigation Loop (Phase 7)

- **Purpose:** when the Evidence Critic finds the assembled evidence
  wanting, decide - deterministically, in plain Python - whether one more
  safe, bounded investigation action is justified, execute it, and
  re-assess. This is what makes AURA genuinely self-correcting rather
  than a single linear pass.
- **Routing is never Claude's job:** `retry_decision`
  (`app/agents/graph.py`) reads only `CriticAssessment`'s *structured*
  enum fields (`evidence_status`, `identity_consistency`, ...) - never
  `recommended_next_investigation`'s free text as an instruction to
  execute. The graph's actual edges are chosen by ordinary Python
  `if`/`return` logic in `app/services/investigation_planner.py::select_investigation_action()`,
  which is pure (no I/O, no LLM call) and unit-tested on its own.
- **Allowlisted actions only:** `InvestigationActionType` is a closed
  `Literal["fetch_additional_filing", "search_recent_news",
  "broaden_news_search", "verify_identity_context", "stop"]`
  (`app/schemas/investigation.py`) - pydantic itself rejects any other
  value, so there is no code path (LLM output or otherwise) that can
  construct an out-of-allowlist action. Execution
  (`app/services/investigation_actions.py::execute_action()`) reuses the
  exact same Phase 3 (`fetch_filings`, `select_filing`,
  `parse_financial_evidence`) and Phase 5 (`investigate_news`) services -
  **no second ProPublica or NewsAPI.org client, and no arbitrary
  URL/shell/code execution anywhere in this file.**
- **Priority order** (see `investigation_planner.py` docstring): weak/
  uncertain identity consistency → re-verify identity; missing/outdated
  financial evidence → fetch a newer filing; a genuinely *failed* news
  search (not merely empty) → retry it once; conflicting or absent news
  coverage → broaden the search window; otherwise → stop.
- **Evidence verification, never fabricated success:** every action's
  result is classified as `executed` (genuine new evidence),
  `no_new_evidence` (the tool ran successfully but found nothing new),
  `failed` (a real tool error, reported with the underlying `user_message`,
  never hidden), or `blocked` (would-be action rejected by the allowlist).
  A single failed action never crashes the loop.
- **Duplicate-action prevention:** each action type may execute at most
  once per investigation (`investigation_history` is checked before an
  action is re-selected) - together with the hard retry bound below, this
  guarantees the loop terminates.
- **Hard retry bound:** `AURA_MAX_INVESTIGATION_RETRIES` (default `2`)
  caps additional investigation actions after the initial Critic
  assessment, so an investigation makes **at most 3 Critic calls total**
  (1 initial + `max_retries`) - `select_investigation_action()` is a pure
  function with zero LLM calls of its own, so the *decision* costs
  nothing beyond re-running the Critic on updated evidence.
- **Identity safety:** every action is scoped to the already-verified EIN;
  `verify_identity_context` re-confirms the same EIN and raises
  `InvestigationIdentityMismatchError` (defensive, should be unreachable)
  if the source ever returned a different one - the verified organization
  is never silently switched.
- **Full audit trail:** `investigation_history` records every attempted
  action, its status, a human-readable summary, and the reason it was
  selected - returned in both the LangGraph state and the
  `POST /api/v1/charities/{ein}/investigate` response body
  (`InvestigationLoopSummary`).
- **Still no verdict:** `final_verdict`, `evidence`, and `confidence`
  remain reserved and unpopulated - Phase 7 never produces a donation
  recommendation or risk score. Phase 8 will consume
  `investigation_history` and the final `critic_assessment`, not replace
  them.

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

By default, all tests run against **mocked** Anthropic, ProPublica, and
NewsAPI.org clients — no network calls, no API credits consumed, no
`NEWS_API_KEY` required. This covers configuration, the FastAPI routes
(health, charity identification, filings, financial metrics, news,
evidence assessment), the LLM provider's error mapping, the ProPublica
client's response handling, identity resolution, the intake agent, filing
selection, Form 990 parsing, the financial ratio calculator, news
search/dedup/relevance/classification, the evidence critic (schema
validation + hallucination defense), and the full nine-node LangGraph
workflow.

To also run the live tests (real, minimal-cost network calls):

```bash
RUN_LIVE_LLM_TEST=true pytest -m live_llm                    # real Claude calls (intake + critic)
RUN_LIVE_INTEGRATION_TESTS=true pytest -m live_integration   # real ProPublica calls
# Add a real NEWS_API_KEY in .env to also run the live NewsAPI.org test -
# without one, it skips with an explicit, honest reason (not a false pass).
# RUN_LIVE_LLM_TEST also requires a real ANTHROPIC_API_KEY in .env.
```

## Future Phases

- **Phase 8** — Verdict (confidence-aware final due-diligence output)
- **Phase 9** — Advanced UI (full investigation dashboard, live agent trace)
- **Phase 10** — LangSmith (tracing/observability)
- **Phase 11** — MCP (Model Context Protocol tool integrations)
- **Phase 12** — Production hardening (rate limiting, auth, deployment)
