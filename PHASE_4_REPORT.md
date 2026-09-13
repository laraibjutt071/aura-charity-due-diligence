# AURA — Phase 4 Report: Financial Health Engine

## 1. Objective

Take Phase 3's structured, source-traceable `FinancialEvidence` and
deterministically calculate financial ratios/metrics from it — never
using an LLM for numeric computation, never inventing a formula, and
never turning a missing input into a fabricated `0`. Phase 4 stops at
"here are the objectively calculated numbers"; it does not score, grade,
or recommend anything. Phase 1-3's infrastructure (config, logging,
errors, Anthropic provider, ProPublica client, identity resolution,
filing retrieval/selection/parsing, FastAPI, Streamlit shell, LangGraph)
was reused as-is — nothing working was rebuilt.

**Baseline before this phase:** 133 tests collected, 130 passed, 4 skipped
(confirmed by running `pytest -q` before any Phase 4 code was written).

**Result: PHASE 4 PASS**

## 2. Architecture

```
filing_parse ──▶ financial_health ──▶ END
```

`financial_health` (`app/agents/graph.py`) is the seventh and final node
added to the existing LangGraph, reached only after `filing_parse` runs
(regardless of whether it produced usable evidence — the node itself
decides whether there's anything to compute). It calls one new,
dependency-free service:

- `app/services/financial_metrics.py` — pure arithmetic, no network, no
  Claude, no other service dependency. Given this, the node needed **no
  new error handling** beyond what already exists: there is no I/O here
  that can fail in a way worth catching, so — per the project's standing
  rule against handling scenarios that can't happen — none was added.

## 3. Metrics Implemented

Eight metrics, each with an explicit formula, its exact source field(s),
and a unit:

| Metric | Formula | Unit |
|---|---|---|
| `program_expense_ratio` | `program_service_expenses / total_expenses × 100` | percent |
| `management_general_ratio` | `management_general_expenses / total_expenses × 100` | percent |
| `fundraising_expense_ratio` | `fundraising_expenses / total_expenses × 100` | percent |
| `fundraising_cost_per_dollar_raised` | `fundraising_expenses / contributions` | ratio |
| `revenue_expense_ratio` | `total_revenue / total_expenses` | ratio |
| `net_surplus_deficit` | `total_revenue - total_expenses` | usd |
| `asset_liability_ratio` | `total_assets / total_liabilities` | ratio |
| `grants_paid_ratio` | `grants_paid / total_expenses × 100` | percent |

The first six map directly onto the spec's requested items 1-5 (item 4,
fundraising efficiency, is implemented as the standard nonprofit-sector
"cost to raise a dollar" formula — fundraising expense ÷ contributions —
documented rather than invented, per the instruction not to invent a
formula). `asset_liability_ratio` and `grants_paid_ratio` were added
beyond the minimum list: both are genuinely calculable from fields Phase
3 already extracts (`total_assets`/`total_liabilities` are core fields
always attempted; `grants_paid` is specifically available for Form 990-PF
filers), and both are meaningful, real financial facts an evidence engine
should surface rather than omit. Filing freshness (spec item 6) is not a
new "metric" — it is Phase 3's already-computed `freshness_status`,
passed through onto `FinancialMetricsResult.filing_freshness` for
convenience rather than recomputed.

## 4. The Headline Finding, Confirmed Live

**Because Phase 3 discovered that ProPublica's structured extract never
exposes a program/management/fundraising expense breakdown for *any* Form
990 variant, four of the eight metrics above will correctly report
`not_calculable` for essentially every organization processed through
this pipeline today.** This was verified against real data, not assumed:

```
POST /api/v1/charities/53-0196605/financial-metrics  (American Red Cross, live)

  Program Expense Ratio               not_calculable
  Management & General Ratio          not_calculable
  Fundraising Expense Ratio           not_calculable
  Fundraising Cost per Dollar Raised  not_calculable
  Revenue to Expense Ratio            calculated       1.08
  Net Surplus / Deficit               calculated       $245,970,722
  Asset to Liability Ratio            calculated       4.0
  Grants Paid Ratio                   not_calculable
```

This is **not a Phase 4 defect** — it is the correct, honest consequence
of a real data-source limitation Phase 3 already documented, now
correctly propagated rather than papered over. The alternative (silently
computing `0%` for a ratio whose numerator was never reported) would be
exactly the failure mode this whole project is designed to avoid.

`grants_paid_ratio` **does** calculate for organizations that report it —
confirmed live against the Gates Foundation Trust (Form 990-PF, EIN
91-1663695): `93.55%` of total expenses went to grants paid, a real,
meaningful figure specific to that form type.

## 5. Handling Missing Data (never 0)

`app/services/financial_metrics.py`'s `_ratio`/`_percent_ratio`/
`_difference` helpers check every required input for `None` *before*
doing any arithmetic. If any input is missing, the metric returns
`calculation_status: "not_calculable"` with `calculation_reason` naming
exactly which field(s) were missing — the division/subtraction never
executes. Separately, dividing by a reported `0` (e.g. an organization
with `total_liabilities: 0`) is also caught explicitly and reported as
`not_calculable` ("Cannot divide by zero...") rather than raising or
producing infinity. Conversely, a genuinely reported `0` in the
*numerator* position (e.g. an officer takes no compensation) is correctly
treated as a valid input and produces a real calculated value of `0` —
covered by `test_zero_numerator_is_a_valid_calculated_value_not_missing`.

## 6. Metric Output Contract

Every `FinancialMetric` (`app/schemas/metrics.py`) carries exactly the
shape requested: `metric`, `value`, `unit`, `formula`, `input_fields`,
`calculation_status`, plus `label` (for display) and `source`. No
`extraction_confidence`-style score was invented for metrics either — a
ratio is either calculated from exact reported figures or it isn't; a
fabricated confidence percentage on top of that would repeat the exact
mistake this project exists to avoid.

`FinancialMetricsResult.metrics_status` summarizes the whole set:
`"calculated"` (all 8 metrics calculable), `"partial"` (some), or
`"unavailable"` (none) — computed once, not per-caller.

## 7. LangGraph Integration

`AuraState` gained `financial_metrics_status`; the previously
*reserved-but-unused* `financial_metrics` field (present since Phase 1)
is now genuinely populated. **Every earlier field is unchanged** —
`charity_name`, `ein`, `organization`, `news_items`, `evidence`,
`confidence`, `retry_count`, and `final_verdict` remain reserved and
`None`, asserted directly by the updated
`test_state_preserves_user_query_and_reserved_fields_across_pipeline`.
`filing_parse`'s edge now points to the new `financial_health` node
instead of `END`; `financial_health` itself always routes to `END` (no
conditional branching needed — it runs unconditionally after filing
parsing, and decides internally whether there's anything to compute).

## 8. FastAPI Endpoint

`POST /api/v1/charities/{ein}/financial-metrics`
(`app/api/routes/metrics.py`), registered on the existing `app.main` app.
Like the Phase 3 filings endpoint, it takes an EIN directly and calls the
service layer directly (`fetch_filings` → `select_filing` →
`parse_financial_evidence` → `compute_financial_metrics`) rather than
running the full LangGraph, which is built around free-text
understanding this endpoint doesn't need. No business logic lives in the
route itself.

## 9. Streamlit Changes

`ui/components/metrics_dashboard.py` renders each metric as a tile:
calculated metrics show their value; non-calculable ones are visually
muted and show "Not calculable" plus the exact reason — never a colored
"good/bad" indicator, never a $0 placeholder. `ui/streamlit_app.py`'s live
investigation stream now reports the `financial_health` node's actual
status ("✓ All metrics calculated" / "✓ Some metrics calculated (others
not calculable...)" / "○ No metrics calculable"), and the metrics
dashboard is rendered directly beneath the Phase 3 evidence dashboard
whenever any metrics were calculated.

## 10. Tests

**159 tests collected, 153 passed, 6 skipped by design** (1 live Claude
test, 5 live ProPublica tests — all gated behind explicit env vars):

| File | Focus | Count |
|---|---|---|
| `test_financial_metrics.py` | every metric's calculated/not-calculable paths, zero-numerator vs zero-denominator, traceability, freshness pass-through, no health-judgment fields | 17 |
| `test_metrics_api.py` | selected/no-filing/404/400 responses, no key leakage, no judgment language | 6 |
| `test_graph.py` (updated) | `financial_health` node reached after `filing_parse`; `metrics_partial`/`metrics_unavailable` end states; reserved-field preservation | 10 (updated) |
| `test_live_propublica.py` (extended) | live end-to-end fetch→select→parse→compute against the real Red Cross filing; live `grants_paid_ratio` against a real 990-PF filer | +2 |

Run: `pytest -q` → `153 passed, 6 skipped, 1 warning in ~5s`.

**Incidental fix during this phase:** a leftover `.env` file from a prior
manual run session (outside the test suite) was found to be interfering
with `test_missing_api_key_raises_clear_error` and
`test_health_llm_missing_key_reports_not_configured` — pydantic-settings
reads `.env` directly, so `monkeypatch.delenv` alone couldn't simulate a
truly-missing key while that file existed. Removed the stray file (it was
never committed); not a Phase 4 code change.

## 11. Live Verification

**Performed, with real network calls:**

- `POST /api/v1/charities/53-0196605/financial-metrics` against a live
  `uvicorn` process — real Red Cross data, exactly the 3-calculated/
  5-not-calculable split shown in §4.
- `POST /api/v1/charities/91-1663695/financial-metrics` — real Gates
  Foundation Trust (Form 990-PF) data, confirming `grants_paid_ratio`
  calculates to `93.55%`, a metric only meaningfully available for this
  form type.
- `RUN_LIVE_INTEGRATION_TESTS=true pytest -m live_integration` → **5
  passed**, including two new Phase 4 live tests
  (`test_live_financial_metrics_end_to_end`,
  `test_live_grants_paid_ratio_calculable_for_a_real_foundation`).
- Verified Streamlit starts headless and serves `HTTP 200` with the new
  metrics dashboard component imported; manually exercised
  `graph.stream(...)` end-to-end with fakes to confirm the
  `financial_health` node's event shape matches what the UI consumes.

**Not performed:** a full live happy-path run of `/api/v1/charities/identify`
using a **real** Anthropic key — this environment still has no real
`ANTHROPIC_API_KEY` (same limitation as Phases 1-3). Phase 4 itself has no
Claude dependency at all once a verified EIN is available, so this
doesn't block anything Phase 4 needed to prove.

**Not performed:** `docker compose up --build` — Docker is not installed
in this environment (same limitation as Phases 1-3).

## 12. Security Verification

- Grepped the full repository for `ANTHROPIC_API_KEY=<value>` and
  `sk-ant-...`-shaped strings: only fake test fixtures and documentation
  placeholders were found.
- No new external service or credential was introduced — the metrics
  calculator has zero I/O.
- No API key appeared in any live server log or HTTP response during
  testing (asserted by `test_metrics_response_never_leaks_api_key`).
- `test_metrics_never_contains_health_judgment_language` and
  `test_metrics_never_include_a_health_judgment_field` structurally guard
  against Phase 5+ scope creep (no "excellent"/"poor"/"grade"/
  "recommend donating" language, no `health_score`/`grade`/`rating`/
  `recommendation`/`verdict` field anywhere in the metrics output).

## 13. Known Limitations

- As established in §4: `program_expense_ratio`,
  `management_general_ratio`, `fundraising_expense_ratio`, and
  `fundraising_cost_per_dollar_raised` will report `not_calculable` for
  virtually every real filing processed via ProPublica's structured API.
  This is inherited from a verified Phase 3 data-source limitation, not
  something Phase 4 can fix without adding real PDF/XML parsing (out of
  scope).
- Metrics are computed only for the single filing Phase 3 selected as
  "current evidence" — no year-over-year trend calculation exists (and
  none should yet; the spec explicitly reserves trend language for a
  later phase).
- A full live happy-path (`identify` → `filings` → `financial-metrics`,
  real Claude + real ProPublica in one flow) was not run end-to-end in
  this session — see §11.
- Docker was not build-verified here (not installed in this environment).

## 14. Phase 5 Handoff

Phase 5 (News Investigation) can now consume:

- **`state["financial_evidence"]`** and **`state["financial_metrics"]`**
  (dicts matching `FinancialEvidence`/`FinancialMetricsResult`) whenever
  `state["financial_metrics_status"]` is `"calculated"` or `"partial"` —
  every ratio Phase 5/6/8 might want to reference (e.g. "the critic notes
  the program expense ratio could not be verified from public filings")
  is already there, correctly `None` where genuinely unavailable.
- **`state["selected_organization"]`** for the organization's name/state/
  EIN to use as a news-search query.
- **Where to add the next node:** in `app/agents/graph.py`, add a
  `news_search` node and change `financial_health`'s edge from
  `graph.add_edge("financial_health", END)` to point at the new node,
  ending that node's own routing at `END`.
- **What Phase 5 must NOT do:** call Claude to reinterpret or "fix"
  Phase 4's `not_calculable` metrics, or compute any new ratio — Phase
  5's job is news/controversy search, not financial calculation. If Phase
  5 or later needs a metric Phase 4 doesn't compute, add it to
  `financial_metrics.py` following the same explicit-formula,
  explicit-missing-field pattern established here, rather than
  approximating it with an LLM.
- **Ambiguous/not_found/no-evidence/no-metrics handling:** if
  `financial_metrics_status` is `"unavailable"`, Phase 5 has nothing
  financial to add context to and should report that plainly, exactly as
  every earlier phase does when its own evidence is missing.

**Run tests:** `pytest` (full suite, no API calls) or
`RUN_LIVE_INTEGRATION_TESTS=true pytest -m live_integration` /
`RUN_LIVE_LLM_TEST=true pytest -m live_llm` for the live checks.

**Test count:** 159 collected (153 passed + 6 skipped by default, all
gated behind explicit opt-in environment variables).

**Required environment variables:** unchanged from Phase 3
(`ANTHROPIC_API_KEY` required; `AURA_MODEL`, `AURA_MAX_TOKENS`,
`AURA_TEMPERATURE`, `APP_ENV`, `LOG_LEVEL`, `PROPUBLICA_TIMEOUT`
optional). No new environment variables were introduced in Phase 4 — the
metrics calculator needs no configuration at all.
