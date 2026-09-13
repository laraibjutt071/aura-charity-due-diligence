# AURA — Phase 9 Report: Investigation Dashboard

## Status

**PASS**

## Objective

Turn the existing, fully-working Phase 1-8 backend (LangGraph pipeline +
FastAPI routes) into a polished, explainable, B2B-style due-diligence
dashboard — without redesigning, duplicating, or re-running any of that
backend logic. The dashboard must render real investigation progress,
organize evidence into clearly-labeled panels (facts vs. calculations vs.
allegations vs. findings vs. organization statements vs. unknowns), make
every claim traceable to a deterministic evidence reference, and — most
critically — never re-invoke the graph (and therefore never re-run the
Phase 8 final assessment) on a plain Streamlit rerun, only on an explicit
"Start Investigation" click.

## Baseline

Confirmed by running `pytest -q` before writing any Phase 9 code, and by
reading the actual current implementation (`ui/streamlit_app.py` and
every `ui/components/*.py` file, `app/agents/graph.py`, `app/api/routes/`)
rather than trusting `PHASE_8_REPORT.md`'s prose alone:

```
Collected: 345
Passed:    337
Skipped:   8
Failed:    0
```

This matched `PHASE_8_REPORT.md` exactly.

## Final Verification

```
Collected: 401
Passed:    393
Skipped:   8
Failed:    0
```

Run: `pytest -q` → `393 passed, 8 skipped, 1 warning in ~25s`. **56 new
tests**, comfortably above the spec's 30-45 target, with zero regressions
and zero weakened assertions.

## Files Changed

**New:** `ui/components/investigation_form.py`,
`ui/components/investigation_status.py`,
`ui/components/evidence_catalog_panel.py`, `ui/components/evidence_badge.py`,
`tests/test_investigation_status.py`, `tests/test_streamlit_dashboard.py`,
`tests/test_streamlit_refresh_safety.py`, `PHASE_9_REPORT.md`

**Removed:** `ui/components/chat.py` (superseded by `investigation_form.py`),
`ui/components/activity.py` (superseded by `investigation_status.py`) -
both confirmed unused anywhere else before deletion (`grep` across the
whole repo)

**Modified:** `ui/streamlit_app.py` (full dashboard rewrite: tabbed
layout, new form, new status panel, renamed session key), `ui/styles/aura.css`
(new step-status dot colors, evidence-badge chip style), `ui/components/verdict_card.py`
(added `render_verdict_explanation`), `ui/components/result_card.py`,
`ui/components/filing_card.py`, `ui/components/metrics_dashboard.py`,
`ui/components/news_card.py`, `ui/components/news_timeline.py` (each
gained an optional evidence-ID badge parameter, backward compatible),
`tests/test_streamlit_smoke.py` (updated to the renamed public function
names), `README.md`

**Untouched (verified via `git status` before every commit-readiness
check):** everything under `app/` — the graph, every service, every
schema, every API route. Phase 9 is a UI-only phase, exactly as scoped.

## Dashboard Architecture

Kept the exact in-process pattern established in Phase 1 rather than
introducing a new integration layer: `ui/streamlit_app.py` calls
`app.agents.graph.get_graph()` directly and streams it, the same way it
always has. This was the smallest safe change available — FastAPI's
routes (`/investigate`, `/final-assessment`, ...) remain fully
independent and were not touched, confirmed by `git status` showing zero
`app/` changes and by the full API smoke test below.

## Investigation UX

`ui/components/investigation_form.py` replaces `st.chat_input` with a
text input + "Start Investigation" button; it returns the query string
only on the exact rerun the button was clicked. `ui/streamlit_app.py::run_investigation()`
is unchanged in its live-streaming mechanism from Phase 8 — it still
iterates `graph.stream(..., stream_mode="updates")` and writes one
`st.write(...)` line per real node event, inside a real `st.status(...)`
block. No `time.sleep()`, no fabricated percentage, and no invented
"thinking..." message exists anywhere in this file (grepped directly).

`ui/components/investigation_status.py::compute_stage_statuses()` is a
**pure function** (no Streamlit, no I/O) mapping real state onto seven
named stages — Identity, Filing Intelligence, Financial Analysis, News
Investigation, Evidence Critic, Investigation Loop, Final Assessment —
each one of `pending` / `completed` / `needs_investigation` /
`unavailable`. A stage is `completed` only when its real status field
says so; a stage the pipeline never reached (e.g. everything after an
ambiguous identity) stays `pending`. 27 dedicated unit tests
(`tests/test_investigation_status.py`) cover every stage individually,
including the specific distinctions the spec called out: a `not_calculable`
metrics status never renders as `completed`, and `no_results` (search ran,
found nothing) is rendered distinctly from `failed` (search itself broke).

Results render across eight tabs (`st.tabs`) instead of one long scroll —
Identity, Filing Intelligence, Financial Analysis, News, Evidence Critic,
Investigation Timeline, Evidence Catalog, Final Verdict — directly
addressing the "not a chatbot demo" / "no information overload"
requirements. Raw structured filing evidence is shown inside a collapsed
`st.expander`, never dumped by default.

## Final Verdict UI

`ui/components/verdict_card.py` is unchanged in its core rendering
(`render_verdict_card`, `render_key_reasons`, `render_concerns`,
`render_positive_indicators`, `render_limitations`,
`render_unresolved_questions`, `render_evidence_sources` — all Phase 8)
and gains one new function this phase: `render_verdict_explanation()`,
an explicit Evidence → Finding → Assessment chain built from the exact
same validated `key_reasons`/`positive_indicators`/`concerns` data — a
different presentation of the same validated content, never a second
reasoning layer invented in the UI. All four verdict categories
(`favorable`/`caution`/`significant_concerns`/`insufficient_evidence`)
and all three confidence levels (`high`/`medium`/`low`) are exercised
end-to-end through the real dashboard in `tests/test_streamlit_dashboard.py`.
No numeric score of any kind appears anywhere — verified both by a
dedicated test scanning all rendered markdown for `risk score`/`trust
score`/`safety score`/`charity score`/`/ 100`, and by the fact that
`FinalVerdict` (unchanged from Phase 8) has no field that could carry one.

## Evidence Traceability

`ui/components/evidence_catalog_panel.py::render_evidence_catalog()`
renders `state["evidence_catalog"]` (unchanged from Phase 8) grouped by
type — every entry is exactly what `app/services/evidence_catalog.py`
generated, never re-derived by the UI. `ui/components/evidence_badge.py`
is a tiny shared chip now wired into the organization card (`ORG-001`),
the filing card (`FILING-001`), the metrics dashboard (`FIN-001`), and
each news card (`NEWS-00N`, matched to the article by its real URL
against the catalog — never invented). Dedicated tests confirm a known
evidence ID renders and an ID for evidence that doesn't exist in a given
scenario (e.g. `NEWS-001` when no news was found) never appears anywhere
in that scenario's rendered output.

## Refresh Safety

This is the phase's single most safety-critical property, and it is
proven **end-to-end**, not just unit-tested. The graph is invoked from
exactly one place in the entire UI — `ui/streamlit_app.py::main()`'s
`if query: st.session_state.investigation_result = run_investigation(query)`
— and `query` is non-`None` only on the rerun
`render_investigation_form()`'s button was clicked (Streamlit's
`st.button()` return value is `True` only on the exact script run where
it was pressed; every other rerun it is `False`). Every other rerun of
the script (a tab switch, an expander toggle, a plain page interaction
within the same session) reads `st.session_state["investigation_result"]`
and renders it as-is.

`tests/test_streamlit_refresh_safety.py` proves this with
`streamlit.testing.v1.AppTest` driving the **real** `ui/streamlit_app.py`
file against a call-counting fake graph substituted for
`app.agents.graph.get_graph`:

- Initial page load: **zero** `graph.stream()` calls.
- One explicit "Start Investigation" click: **exactly one** call.
- Five subsequent bare `.run()` reruns (simulating tab switches/expander
  toggles): **zero** additional calls each time, and
  `investigation_result` remains the exact same object throughout.
- Submitting empty/whitespace text: **zero** calls (the form itself
  guards against this).
- A second, deliberate "Start Investigation" click with a new query:
  **is** allowed to call the graph again (call count becomes 2) — only
  *implicit* reruns are blocked, not legitimate new investigations.

This was verified against a monkeypatch strategy confirmed to work
correctly *before* writing the tests: `AppTest` re-executes
`ui/streamlit_app.py`'s top-level code (including its `from
app.agents.graph import get_graph` import statement) on every `.run()`,
so patching `app.agents.graph.get_graph` at its source module reliably
affects every subsequent rerun within the same `AppTest` instance.

## API Verification

No API route file was modified this phase. Live-verified anyway, on the
same running server, that Phase 9's UI-only changes left the backend
completely unaffected:

- `GET /health` → `{"status": "ok", "service": "aura-api"}`, unchanged.
- `POST /api/v1/charities/53-0196605/final-assessment` (real ProPublica
  lookup + a fake Anthropic key) → real 24-filing ProPublica lookup,
  real Anthropic 401, the same Phase 8 deterministic
  `insufficient_evidence` safety-rule response as before Phase 9 — byte-
  for-byte the same behavior.

Full mocked test coverage of every route (`test_charities_api.py`,
`test_filings_api.py`, `test_metrics_api.py`, `test_news_api.py`,
`test_evidence_assessment_api.py`, `test_investigate_api.py`,
`test_final_assessment_api.py`) continues to pass unchanged — none of
these files were touched this phase.

## Security Verification

- Grepped every changed/new UI and test file for `sk-ant-[a-zA-Z0-9]`,
  `api[_-]?key\s*=\s*['"]`, `Authorization:`, and `Bearer [a-zA-Z0-9]`:
  only expected test fixtures (`"sk-ant-test-key"`, each also asserted
  to never leak into rendered dashboard markdown) were found.
  `tests/test_streamlit_dashboard.py::test_dashboard_source_never_contains_hardcoded_secrets`
  runs this same grep as an automated test against every file under `ui/`.
- `.env` (created transiently for live verification, containing only a
  fake key) was deleted after use and confirmed absent from `git status`
  before committing; `.gitignore` already covers it.
- No new secret or credential was introduced — the dashboard reads
  configuration only via the existing `get_settings()` path, exactly as
  every prior phase's UI did.
- The live server log and every AppTest-rendered markdown string were
  grepped for the fake key used in testing: zero matches in both.

## Manual Verification

**Live-verified:**

- Started `uvicorn app.main:app` and confirmed `/health` and
  `/final-assessment` behave identically to Phase 8 (see "API
  Verification" above) — the backend is provably unaffected.
- Started `streamlit run ui/streamlit_app.py` with the same
  fake-Anthropic-key `.env` and confirmed the dashboard serves
  (`200` on `http://localhost:8501`) with a clean startup log (no
  exception, no traceback).
- `tests/test_streamlit_smoke.py::test_streamlit_app_imports_without_error`
  performs a genuine Python import (not just `ast.parse`) of the fully
  rewritten `ui/streamlit_app.py`, catching any broken component wiring.
- The full `tests/test_streamlit_dashboard.py` suite (24 tests) drives
  the **actual** dashboard script through `AppTest` for every verdict
  category, the ambiguous/not-found/verified identity branches, evidence
  catalog contents, allegation-safety, not-calculable rendering, and
  no-results-vs-failure distinctness — this is substantially stronger
  evidence of correctness than a manual click-through would provide,
  since it exercises the literal production code path with a real
  compiled graph.

**Not performed:** an interactive, human, browser-driven click-through
(no browser automation tool is available in this environment - the same
limitation documented in every prior phase's report). `AppTest`
compensates significantly here: unlike a static import check, it
actually executes widget interactions, script reruns, and session-state
persistence exactly as a real browser session would drive them, which is
why the refresh-safety guarantee above is treated as proven rather than
merely inferred.

## Known Limitations

- No literal browser screenshot or human click-through was performed
  (no browser automation tool available). `AppTest`-driven end-to-end
  execution is the strongest verification available in this environment
  and was used throughout instead.
- The evidence catalog's granularity is exactly what Phase 8 already
  provides — e.g. all financial metrics share one `FIN-001` reference
  rather than a distinct ID per metric. Phase 9 does not invent finer
  IDs, since doing so would mean the UI fabricating evidence structure
  the backend never validated.
- `docker compose up --build` was not run (Docker was investigated
  earlier in this session and found not installed in this environment;
  unrelated to Phase 9's UI-only scope).
- Live Claude success was not observed (no real `ANTHROPIC_API_KEY` in
  this environment) - the same limitation every prior phase has
  documented. The dashboard's rendering of a live Claude verdict is
  therefore verified only against faked-but-realistic verdict payloads,
  not an actual model response.
- Ruff was not added — confirmed once again absent from this project's
  toolchain (no `pyproject.toml`, absent from `requirements.txt`); it was
  not introduced for this phase, per the spec's own explicit instruction.

## Phase 10 Handoff

Phase 10 (per the project's own future-phases list: LangSmith / tracing
and observability) can now consume:

- A stable, tabbed dashboard structure (`render_dashboard()` in
  `ui/streamlit_app.py`) if it needs to add a new observability panel -
  a ninth tab would be a natural, minimally invasive extension.
- `ui/components/investigation_status.py::compute_stage_statuses()` as a
  ready-made source of per-stage state for any tracing/timeline overlay.
- The `evidence_catalog`/`final_verdict` state shape is stable and
  unchanged from Phase 8 - any observability layer reading investigation
  outcomes can rely on it.
- **What Phase 10 must NOT do:** re-introduce a second way to invoke the
  graph (e.g. a "refresh trace" button that silently re-runs
  `final_assessment`) — the refresh-safety guarantee this phase
  established and tested must be preserved by any future UI addition.
