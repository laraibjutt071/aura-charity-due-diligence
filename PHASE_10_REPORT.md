# AURA — Phase 10 Report: LangSmith Observability

## Status

**PASS**

## Objective

Add optional, additive LangSmith observability to AURA's LangGraph
pipeline so an engineer can answer "what happened during this
investigation" - which nodes ran, in what order, how long each took,
how many retries occurred and why, whether the final assessment ran or
was safely skipped, and where an error happened - without changing any
application behavior, without adding a second Anthropic client, without
duplicating business logic into tracing callbacks, and without ever
sending a secret, raw state, or private chain-of-thought to LangSmith.

## Baseline

Confirmed by running `pytest -q` before writing any Phase 10 code:

```
Collected: 401
Passed:    393
Skipped:   8
Failed:    0
```

This matched `PHASE_9_REPORT.md` exactly.

## Final Verification

```
Collected: 457
Passed:    449
Skipped:   8
Failed:    0
```

Run: `pytest -q` → `449 passed, 8 skipped, 1 warning in ~21s`.

## New Tests

**56** (`test_observability_sanitization.py`: 18, `test_observability_config.py`: 12,
`test_health_observability_api.py`: 6, `test_observability_tracing.py`: 20).
Zero existing tests were weakened; every Phase 1-9 test file is
byte-for-byte unmodified this phase.

## Files Changed

**New:** `app/observability/__init__.py`, `app/observability/config.py`,
`app/observability/sanitization.py`, `app/observability/tracing.py`,
`tests/test_observability_sanitization.py`, `tests/test_observability_config.py`,
`tests/test_observability_tracing.py`, `tests/test_health_observability_api.py`,
`PHASE_10_REPORT.md`

**Modified:** `app/core/config.py` (4 new optional `LANGCHAIN_*` settings
fields), `app/agents/graph.py` (every node registration in `build_graph()`
wrapped with `traceable_node(name)` - no node function body touched),
`app/api/routes/health.py` (new `GET /health/observability`),
`ui/streamlit_app.py` (`run_investigation()` wrapped in
`traced_investigation()`; new informational observability caption in
`main()`), `requirements.txt` (`langsmith==0.12.4` pinned explicitly -
was already installed as a transitive dependency of `langgraph`, now
pinned since AURA's own code imports it directly), `.env.example`,
`README.md`

## Dependency Changes

`langsmith==0.12.4` and `langchain-core==1.6.2` were **already installed**
as transitive dependencies of `langgraph==1.2.11` before this phase - no
new package had to be added to make LangSmith importable. `langsmith`
is now explicitly pinned in `requirements.txt` since `app/observability/`
imports it directly (a project convention: pin what you import, don't
rely on a transitive dependency's version floating). `langchain` (the
full package, as opposed to `langchain-core`) is **not** installed and
was not added - AURA never uses LangChain chains/agents/models, only
LangGraph's own `StateGraph` (unchanged since Phase 1) plus `langsmith`'s
tracing primitives directly.

## Configuration

Four new optional `Settings` fields in `app/core/config.py`, none
required, none defaulting to anything that enables tracing:

| Variable | Default | Purpose |
|---|---|---|
| `LANGCHAIN_TRACING_V2` | `false` | Explicit opt-in flag. |
| `LANGCHAIN_API_KEY` | unset | LangSmith API key. Tracing stays off without it even if the flag above is `true`. |
| `LANGCHAIN_PROJECT` | `aura` | LangSmith project name. |
| `LANGCHAIN_ENDPOINT` | unset | Only for a self-hosted LangSmith deployment. |

`app/observability/config.py::is_tracing_enabled()` requires **both**
the flag and a non-empty key - `RUN LangSmith is configured but
disabled` and `flag set but no key` both correctly resolve to "off."
`get_observability_status()` returns a small, always-safe
`ObservabilityStatus` (`enabled`, `project`, `reason`) - the actual key
value is never included in any return value, log line, or exception
message, verified directly by
`test_status_never_exposes_the_api_key`/`test_observability_health_never_leaks_the_api_key`.

**Important discovery about `.env` vs. real environment variables:**
`pydantic-settings`' `BaseSettings(env_file=".env")` reads `.env`
*internally* and does **not** mutate `os.environ` (verified directly
this session - a value set only in `.env` is visible to `Settings()` but
invisible to a raw `os.environ.get(...)` call). Because of this,
`app/observability/tracing.py` never relies on ambient environment
variables for its own decision-making - it always constructs an
explicit `langsmith.Client(api_key=..., api_url=...)` from `Settings`
and passes it via `client=` to every `traceable`/`trace` call, rather
than trusting `langsmith`'s own env-based auto-detection. This is also
why the module never blindly copies `Settings` values into
`os.environ` - doing so would re-introduce the ambient-auto-trace risk
described below for every process, not just ones where an operator
happens to export real shell environment variables.

## Trace Architecture

```
AURA Investigation
   |
   +-- intake
   +-- charity_lookup
   +-- resolve_identity
   +-- filing_fetch
   +-- filing_select
   +-- filing_parse
   +-- financial_health
   +-- news_investigation
   +-- evidence_critic
   +-- retry_decision
   |     +-- investigation_action
   |     +-- evidence_critic
   |     +-- retry_decision
   |     +-- ... (bounded by AURA_MAX_INVESTIGATION_RETRIES)
   |
   +-- final_assessment
```

Every name above is the real, exact LangGraph node name from
`app/agents/graph.py` - none invented. `app/observability/tracing.py::traceable_node(name)`
wraps each node's registered callable at the exact point `build_graph()`
calls `graph.add_node(name, ...)` - no node factory function or node
body was touched. The top-level "AURA Investigation" span is created by
`traced_investigation()`, entered once in
`ui/streamlit_app.py::run_investigation()` around the entire
`graph.stream(...)` loop; every node trace created inside that `with`
block automatically nests under it via LangSmith's own run-tree
propagation - no extra wiring needed per node.

**Scope decision, stated honestly:** this phase instruments the
**LangGraph-invoked path** (the Streamlit dashboard's `graph.stream()`
call) fully. The EIN-direct API endpoints (`/investigate`,
`/final-assessment`) call `app/services/investigation_orchestrator.py`,
which composes the same underlying service functions directly and never
invokes the compiled graph at all (a Phase 7/8 architectural decision,
unchanged) - so no `traceable_node`-wrapped node ever runs for those
two endpoints. Live-verified this phase (see "API Verification" below):
both endpoints work identically to before Phase 10, with or without
tracing configured. Extending tracing to the orchestrator path is a
reasonable Phase 11+ increment, not implemented here to avoid the scope
creep the spec explicitly warned against ("do not turn LangSmith into a
second application").

## Node Observability

`app/observability/tracing.py::_safe_node_output_metadata()` curates a
small, per-node-type set of already-existing application outputs -
never the raw state:

| Node | Captured fields |
|---|---|
| `charity_lookup` | `status`, `candidate_count` |
| `resolve_identity` | `status`, `identity_status`, `identity_confidence`, `organization_ein`, `organization_name` |
| `filing_fetch` | `status`, `filing_count` |
| `filing_select` | `status`, `filing_status` |
| `filing_parse` | `status`, `financial_evidence_status` |
| `financial_health` | `status`, `metrics_status`, `calculable_metrics`, `not_calculable_metrics` |
| `news_investigation` | `status`, `news_status`, `articles_found`, `articles_relevant` |
| `evidence_critic` | `status`, `critic_status`, `evidence_status`, `confidence` |
| `retry_decision` | `status`, `retry_status`, `retry_reason`, `retry_count`, `selected_action` |
| `investigation_action` | `status`, `action_type`, `action_status`, `retry_count` |
| `final_assessment` | `status`, `final_assessment_status`, `verdict`, `confidence`, `evidence_reference_count`, `skipped_by_safety_gate`, `safety_override` |

`organization_ein`/`organization_name` (public ProPublica registry data)
appear only on `resolve_identity` and the top-level investigation span -
not repeated on every subsequent node. Every field is sanitized through
`app/observability/sanitization.py::sanitize_metadata()` as a final
defensive layer before being sent, on top of never including
unstructured/free-text content to begin with.

## LLM Observability

No second Anthropic client and no new LLM abstraction were introduced.
`evidence_critic` and `final_assessment` are traced exactly like every
other node - the same `traceable_node()` wrapper, the same curated
metadata (their real evidence-status/verdict fields, never the prompt or
Claude's raw text response). The existing `AnthropicProvider`
(`app/llm/anthropic_provider.py`) is completely untouched.

## Retry Loop Observability

`retry_decision` and `investigation_action` traces make the Phase 7 loop
directly readable: `retry_status`/`retry_reason`/`retry_count`/
`selected_action` on the former, `action_type`/`action_status` on the
latter. `retry_decision` remains exactly the deterministic Python
function it was in Phase 7 - `traceable_node()` only observes its
return value after the real decision has already been made; it cannot
and does not influence which branch the graph takes next.
`tests/test_observability_tracing.py` exercises no-retry, one-retry,
max-retries-reached, and critic-unavailable scenarios, asserting on the
exact recorded trace metadata for each.

## Final Assessment Observability

`final_assessment`'s trace includes `skipped_by_safety_gate` (derived
from Phase 8's own `FinalVerdict.model is None` provenance stamp - never
a new judgment, just a friendly label for an existing signal) and
`safety_override` (derived from the Critic's own `evidence_status ==
"insufficient_evidence"`, matching Phase 8's documented deterministic
override exactly). Both are proven live: `test_final_assessment_trace_shows_skipped_by_safety_gate`
confirms **zero** additional Claude calls happen when the Critic never
completed, and `test_final_assessment_trace_shows_safety_override`
confirms the trace reflects the override without inventing a second
verdict engine. `test_no_duplicate_claude_calls_with_tracing_enabled`
and the graph-node-count test (`test_every_real_node_produces_a_trace_run`,
asserting the traced node set matches exactly, with `final_assessment`
appearing exactly once) confirm the node still executes exactly once
per completed investigation, unchanged from Phase 8.

## Security

**Sanitization (`app/observability/sanitization.py`):** pattern-based
redaction of Anthropic keys (`sk-ant-...`), LangSmith keys (`lsv2_...`),
Firebase/Google keys (`AIza...`), PEM private-key blocks, `Bearer ...`
tokens, `Authorization: ...` headers, and generic
`api_key`/`token`/`secret`/`password` assignments - plus outright
redaction of any dict value under a sensitive-sounding key
(`authorization`, `api_key`, `credential`, `cookie`, ...) regardless of
its shape. 18 dedicated tests cover each pattern individually and
confirm ordinary evidence text (organization names, EINs, evidence IDs)
passes through completely unchanged.

**No raw state, no chain-of-thought, minimized PII:** enforced
structurally by `_safe_node_output_metadata()`'s explicit per-node field
lists (never a blanket `dict(state)`) - `test_no_raw_state_reaches_trace_payload`
asserts every recorded trace payload has fewer than 10 keys (a raw state
dump would have dozens), and `test_no_reasoning_summary_text_reaches_trace_payload`
plants a distinctive string in a fake Critic's `reasoning_summary` and
confirms it never appears in any trace payload.

**The ambient auto-trace discovery (the most important finding this
phase):** LangGraph's compiled graphs are themselves LangChain
Runnables. Empirically verified this session: simply having
`LANGCHAIN_TRACING_V2`/`LANGCHAIN_API_KEY` present as *real process
environment variables* makes LangChain automatically trace every node's
**raw, full** state to LangSmith - entirely independent of any code in
`app/observability/`, and in direct violation of "never log full raw
state." This is documented behavior of the underlying LangChain/LangSmith
integration, not a bug AURA introduced, but it had to be actively
defended against. The fix: `traced_investigation()` wraps every real
graph invocation in `langsmith.run_helpers.tracing_context(enabled=False)`,
which suppresses that ambient behavior; AURA's own explicit traces
(`traceable_node()`'s `ls_traceable(..., enabled=True, ...)` and
`traced_investigation()`'s own `trace(...)` call) are **not** subject to
that suppression, verified directly with a live (fake-key,
unreachable-endpoint) reproduction before writing the fix, and again
after, confirming the ambient raw-state trace no longer fires while
AURA's own curated trace still does.

**This exact issue also surfaced during test development**: two early
test-writing mistakes (leaving `get_langsmith_client` unpatched while
setting real `LANGCHAIN_TRACING_V2=true`/`LANGCHAIN_API_KEY=...` test
env vars, and a test helper calling `graph.invoke()` directly instead of
through the ambient-suppressing `traced_investigation()`) caused a
**real** `langsmith.Client` to be constructed during test runs, spinning
up background worker threads that retried against the real
`api.smith.langchain.com` for minutes after pytest itself had already
reported all tests passing. Both were found and fixed during this
session (see `tests/test_observability_tracing.py`'s `_isolate_client_cache`
autouse fixture and the `tracing_context`-wrapped `_run_graph()` helper) -
documented here in full rather than silently cleaned up, since it is
directly relevant to why the ambient-suppression design exists at all.

**Grep sweep:** every changed/new file was grepped for
`sk-ant-[a-zA-Z0-9]`, `lsv2_[a-zA-Z0-9_]{10}`, `api[_-]?key\s*=\s*['"]`,
`Authorization:`, and `Bearer [a-zA-Z0-9]` - only expected test fixtures
were found (`test_observability_config.py`/`test_health_observability_api.py`
use `"lsv2_pt_fake..."`-shaped values, each also asserted to never leak
into a response/status). Live server and Streamlit logs from manual
verification (below) were grepped for the actual fake key values used -
zero matches in either.

## Graceful Degradation

Verified **empirically**, not assumed:

1. **No LangSmith key at all (the default):** `is_tracing_enabled()`
   returns `False`; `traceable_node()`/`traced_investigation()` call the
   wrapped function/no-op immediately, with zero LangSmith imports
   triggered beyond the module-level lazy check.
2. **Invalid/forbidden key, real network:** a real `@traceable`-wrapped
   call against `https://api.smith.langchain.com` with a syntactically
   plausible but invalid key returns the correct result from the wrapped
   function, logs an ingest failure internally, and does not raise to
   the caller - confirmed with `curl`-equivalent direct Python
   reproduction before writing any of AURA's own code.
3. **Completely unreachable endpoint:** same result - the wrapped
   function still executes exactly once, quickly (no hang), and its
   result/exception (if the *underlying* function itself raises) is
   preserved correctly.
4. **A bug in AURA's own metadata-extraction code:** the real
   `langsmith.traceable` decorator itself already catches exceptions
   raised inside `process_inputs`/`process_outputs`, logs a warning, and
   still calls the wrapped function normally - verified directly.
   `traceable_node()`'s own wrapper adds one more defensive layer on top
   (a try/except around the entire tracing *setup* phase, never around
   the final `traced_fn(state)` call itself) so that even a broken
   client factory or corrupted cache can never cause a node - and
   therefore never a Claude call - to run twice.
   `test_process_outputs_bug_does_not_prevent_node_execution` and
   `test_cached_client_lookup_failure_falls_back_to_untraced_execution`
   lock in both layers.

## Streamlit Verification

Phase 9's mandatory refresh-safety guarantee was re-run with tracing
**enabled** end-to-end (`test_refresh_safety_holds_with_tracing_enabled`):
one explicit "Start Investigation" click still produces exactly one
`graph.stream()` call (one Critic call in this scenario), and reruns
still produce zero additional calls - tracing changes nothing about
when the graph is invoked. The full pre-existing Phase 9 dashboard and
refresh-safety suites (`test_streamlit_dashboard.py`,
`test_streamlit_refresh_safety.py`) pass completely unmodified.

**Live-verified:** started `streamlit run ui/streamlit_app.py` with a
real `.env` (`LANGCHAIN_TRACING_V2=true`, a fake-but-plausible
`LANGCHAIN_API_KEY`, a fake Anthropic key) and drove the real script via
`AppTest`. The new observability caption rendered correctly ("🟢
Observability: LangSmith tracing enabled (project: aura-live-verification)"),
a real investigation attempt ran to completion with no application
exception despite the fake LangSmith key producing real (failed) network
activity in the background, and the server log contained zero instances
of either fake secret value.

## API Verification

No API route's business logic was modified. Live-verified on a running
server with tracing enabled: `GET /health` unchanged
(`{"status": "ok", "service": "aura-api"}`); the new `GET
/health/observability` correctly reports `{"enabled": true, "project":
"aura-live-verification", "reason": null}` without the key appearing
anywhere in the response; `POST /api/v1/charities/{ein}/final-assessment`
and `POST /api/v1/charities/identify` behave identically to their
pre-Phase-10 behavior (real ProPublica lookups, real Anthropic 401s,
clean error mapping) - confirming the EIN-direct/orchestrator endpoints
are genuinely unaffected by this phase, consistent with the scope
decision documented above. Full mocked regression suite for every route
(`test_charities_api.py` through `test_final_assessment_api.py`) passes
unmodified alongside 6 new `test_health_observability_api.py` tests.

## Real LangSmith Verification

**SKIPPED — NO REAL LANGSMITH API KEY.** This environment has no real
`LANGCHAIN_API_KEY`. Every "enabled" scenario in this report and its
test suite used a syntactically-plausible-but-fake key
(`lsv2_pt_...`) against either the real public LangSmith endpoint (which
correctly returned real `403 Forbidden`/connection-refused responses,
proving genuine network attempts and graceful handling of them) or an
intentionally unreachable endpoint. No claim of a verified real
LangSmith trace, project, or dashboard view is made anywhere in this
report - only that AURA's own code behaves correctly under real,
observed failure conditions.

## Docker

**NOT VERIFIED** - Docker was investigated earlier in this session and
found not installed in this environment (unrelated to Phase 10's scope;
carried forward from every prior phase's report).

## Known Limitations

- **No real LangSmith cloud trace was observed** (no API key) - the
  mechanism is proven correct via the local fake and live-but-failing
  real network attempts, not via inspecting an actual populated
  LangSmith dashboard.
- **The EIN-direct API endpoints (`/investigate`, `/final-assessment`)
  are not traced** - they never invoke the compiled LangGraph at all
  (a pre-existing Phase 7/8 architectural fact, not a Phase 10
  regression). Only the Streamlit dashboard's graph-driven path is
  instrumented. Extending tracing to the orchestrator's own service
  calls is a reasonable, explicitly-deferred future increment.
- **Sanitization is pattern-based, not exhaustive** - it catches the
  concrete, checkable secret shapes this project's own credentials (and
  common third-party ones) take; a sufficiently unusual secret format
  could in principle slip through free text, though curated metadata
  never includes free text to begin with.
- **This phase's own debugging surfaced a real, non-obvious risk**
  (LangChain's ambient auto-trace of raw state whenever real
  `LANGCHAIN_TRACING_V2`/`LANGCHAIN_API_KEY` environment variables are
  set, independent of AURA's own code) - mitigated via
  `tracing_context(enabled=False)`, but worth calling out explicitly:
  any *future* code that invokes `graph.stream()`/`graph.invoke()`
  outside of `traced_investigation()` would reintroduce this exact
  ambient-leak risk if real LangSmith env vars happen to be set. New
  graph-invocation call sites should always go through
  `traced_investigation()`.
- Docker was not build-verified here (not installed in this environment).

## Phase 11 Handoff

Phase 11 (MCP, per the project's own future-phases list) can now
consume:

- A stable, additive observability layer (`app/observability/`) that
  any new tool/agent integration can reuse for its own tracing needs
  without inventing a second sanitization or configuration scheme.
- `GET /health/observability` as a safe way to check tracing status from
  outside the process.
- The documented ambient-auto-trace risk and its mitigation
  (`tracing_context(enabled=False)` inside `traced_investigation()`) -
  any new code path that invokes the compiled graph must route through
  `traced_investigation()` (or an equivalent explicit suppression) to
  avoid reintroducing raw-state leakage if real LangSmith environment
  variables happen to be present.
- **What Phase 11 must NOT do:** treat this observability layer as a
  place to add business logic (routing, verdicts, retries) - it remains
  strictly observational, exactly as Phase 10 established.
