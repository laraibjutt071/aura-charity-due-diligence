# AURA — Phase 2 Report: Charity Identification & Verification

## 1. Objective

Convert a user's natural-language charity request into a structured search
query, search the real ProPublica Nonprofit Explorer API, identify the
correct organization, resolve ambiguity deterministically, and return a
verified charity identity — with no fabricated charities, no hardcoded
results, and no LLM-invented confidence scores. Phase 1's infrastructure
(config, logging, errors, Anthropic provider, FastAPI, Streamlit shell) was
reused as-is; nothing in it was rebuilt or replaced.

**Result: PHASE 2 PASS**

## 2. Architecture

```
START -> intake -> charity_lookup -> resolve_identity -> END
           │              │                  │
           ▼              ▼                  ▼
    Claude (intake    ProPublica API   Deterministic identity
    agent, fuzzy      (real HTTP,      resolution (no LLM -
    name/state         no API key)     explainable scoring)
    extraction)
```

`app/agents/graph.py` implements this as a LangGraph `StateGraph` with
conditional routing: `intake` routes to `charity_lookup` only on a
successfully parsed query (otherwise straight to `END`); `charity_lookup`
routes to `resolve_identity` only on a successful registry call; and
`resolve_identity` has a three-way conditional edge keyed on
`identity_status` (`verified` / `ambiguous` / `not_found`) — today all three
branches terminate at `END`, but the routing infrastructure is in place for
Phase 3 to redirect `verified` into a new `filing_fetch` node without
restructuring the graph.

Both the FastAPI endpoint and the Streamlit UI call the **same** compiled
graph (`app.agents.graph.get_graph()`) — no logic is duplicated between
them. The Streamlit UI calls it in-process (consistent with the pattern
Phase 1 established and documented); FastAPI exposes it over HTTP.

## 3. Intake Agent

`app/agents/intake.py::parse_charity_query()` uses the existing
`LLMProvider`/`AnthropicProvider` from Phase 1 unchanged — no new LLM
integration code was written. Claude is prompted (system prompt +
JSON-only instruction) to extract `charity_name` and `state` from free
text. **EIN extraction is deliberately not trusted to the model:** a
regex (`\d{2}-?\d{7}`) deterministically finds and normalizes any EIN in
the raw text, and that regex-extracted value always overrides whatever
Claude returns for `ein` — verified by
`test_regex_ein_overrides_model_ein`, which simulates the model
hallucinating a different EIN and confirms the correct one wins. This
directly satisfies the project rule that a valid EIN must never be
altered or misread.

The model's JSON response is parsed defensively (strips markdown code
fences, extracts the first `{...}` block) and validated through
`CharitySearchQuery`; failures map to `IntakeParsingError` (couldn't
understand Claude's response) or `IntakeValidationError` (structured
data failed validation) — both existing-style `AuraError` subclasses,
never a raw stack trace.

## 4. ProPublica Integration

`app/services/propublica_client.py` calls the **real** ProPublica
Nonprofit Explorer API v2 (`https://projects.propublica.org/nonprofits/api/v2`,
verified against the live published documentation before writing any
code — not assumed from training data):

- `GET /search.json?q=...&state[id]=...&page=...` for name search
- `GET /organizations/{ein}.json` for exact EIN lookup

No API key is required (it's a public API), so there are no ProPublica
credentials to protect. All HTTP concerns — timeout (`PROPUBLICA_TIMEOUT`,
default 10s), connection errors, non-2xx responses, malformed/missing-field
JSON — are mapped to specific `CharityLookupTimeoutError` /
`CharityLookupConnectionError` / `CharityLookupResponseError` types, added
to the existing `app/core/errors.py` hierarchy. Records missing an EIN or
name are silently dropped rather than passed through with fabricated
values. **Live-verified**: see §13.

## 5. Organization Schema

`app/schemas/charity.py::OrganizationCandidate` maps directly onto fields
ProPublica actually returns (`ein`, `name`, `sub_name`, `city`, `state`,
`address`, `zipcode`, `ntee_code`) plus two derived-but-real fields:
`classification` (a display string like `501(c)(3)`, computed from the
IRS `subseccd` code ProPublica returns — not guessed) and `profile_url`
(ProPublica's own `guidestar_url` when present, else a constructed link to
the organization's ProPublica profile page — never a fabricated URL).
Anything ProPublica doesn't return is `None`, never invented.

## 6. Identity Resolution

`app/services/identity_resolution.py` is **entirely deterministic** — no
LLM call. Resolution order:

1. **Exact EIN match** — decisive whenever the query specifies an EIN;
   an EIN identifies at most one real organization.
2. **Name similarity** (`difflib.SequenceMatcher` on normalized names,
   also checked against `sub_name`) plus a **state-match bonus**
   (+0.05) plus a **token-containment signal**: if every significant
   word in the user's query name appears in a candidate's name (e.g.
   "Red Cross" inside "American National Red Cross"), that candidate
   earns at least a MEDIUM-tier score (0.70) — enough to be surfaced as
   a plausible match, but never enough on its own to trigger a silent
   auto-verification.

A single candidate is `verified` only if it scores HIGH (≥0.90) **and**
clearly beats the next-best candidate by ≥0.15 (`AMBIGUITY_GAP`). Ties or
multiple HIGH/MEDIUM candidates are `ambiguous`. No candidates, or only
LOW-scoring ones, are `not_found`. This was verified against the project's
own worked example: querying "Red Cross" against American National Red
Cross / Red Cross of Central Ohio / Red Cross Foundation correctly returns
`ambiguous` with all three candidates, rather than silently picking one
(`test_multiple_similar_candidates_are_ambiguous`,
`test_full_pipeline_ambiguous_route`).

## 7. Confidence Logic

Every score maps to `HIGH` (≥0.90) / `MEDIUM` (≥0.60) / `LOW` (<0.60) via
named constants in `identity_resolution.py`, and every `IdentityCandidate`
carries a `reasons: list[str]` explaining *why* it scored that way (e.g.
`"Exact EIN match"`, `"Strong name match"`, `"State matches"`,
`"Charity name contains all query terms"`, `"Registered as 501(c)(3) in
the IRS registry"`). No confidence value is ever produced by asking Claude
to rate a match — see `test_reasons_are_explainable_strings`.

## 8. LangGraph Changes

`AuraState` gained `charity_query`, `candidates`, `selected_organization`,
`identity_status`, `identity_confidence`, `identity_reasons`, and `errors`.
**Every Phase 1 field was preserved unchanged** (`charity_name`, `ein`,
`organization`, `filings`, `financial_metrics`, `news_items`, `evidence`,
`confidence`, `retry_count`, `final_verdict`) and remains reserved,
unpopulated, for later phases — asserted directly by
`test_state_preserves_user_query_and_phase1_fields_across_pipeline`.

`build_graph()` now accepts optional `llm_provider` / `propublica_client`
for dependency injection (used throughout the test suite so no test hits
a real network or requires real credentials); when omitted, real
implementations are constructed lazily from `Settings` the first time a
node actually executes — never at graph-compile time, so `build_graph()`
itself never requires `ANTHROPIC_API_KEY` to be set.

## 9. FastAPI Endpoint

`POST /api/v1/charities/identify` (`app/api/routes/charities.py`), added to
the existing `app.main` app instance — no second `FastAPI()` app was
created. It invokes the same compiled graph, maps `intake_error` /
`lookup_error` states to a 400 with the underlying clean error message, and
otherwise returns a typed `IdentifyResponse` (`status`, `organization`,
`confidence`, `reasons`, `candidates`, `source`). **Live-verified end to
end**: see §13.

## 10. Streamlit Changes

`ui/streamlit_app.py` now calls `graph.stream({"user_query": query},
stream_mode="updates")` and renders each node's *actual* reported status as
it arrives (via `st.status(...)`) — "🔍 Understanding request..." only
turns into "✓ Request understood" when the `intake` node's status is
literally `intake_complete`; "🔎 Searching nonprofit registry..." only
shows "✓ Organizations found (N)" when `charity_lookup` reports
`lookup_complete`; "🧠 Verifying organization identity..." only shows "✓
Charity identified" when `resolve_identity` reports `verified`. Any
failure at any step immediately marks the status widget as failed and
shows the real error — never a fake success. New components:
`ui/components/result_card.py` (verified-organization card, ambiguous
candidate selector with a "Confirm selection" interaction, not-found
state) and `ui/components/errors.py` (clean error display). Verified live:
`streamlit run ui/streamlit_app.py --server.headless true` served `HTTP
200` with no runtime errors, and `graph.stream(...)` was manually exercised
end-to-end with injected fakes to confirm the exact update shape the UI
consumes.

## 11. Error Handling

All five required user-facing messages are implemented verbatim and are
the actual default messages on their corresponding exception classes (not
just UI copy — the same string reaches the API's JSON error body too):

| Scenario | Message |
|---|---|
| Missing query | "Please enter a charity name or EIN." |
| API timeout | "Charity registry is temporarily unavailable. Please try again." |
| No results | "No matching organization was found in the searched registry." |
| Multiple matches | "Several organizations may match your request. Please select one." |
| Invalid input | "Please provide a valid charity name or EIN." |

No raw stack trace is ever returned to a client — FastAPI's existing
`AuraError`/generic exception handlers (unchanged from Phase 1) still
intercept everything, and Streamlit only ever displays `user_message`
values.

## 12. Tests

**86 tests collected, 83 passed, 3 skipped by design** (1 live Claude test,
2 live ProPublica tests — all gated behind explicit opt-in env vars so the
default suite never touches the network or spends credits):

| File | Focus | Count |
|---|---|---|
| `test_schemas_charity.py` | EIN normalization, query validation | 13 |
| `test_propublica_client.py` | search/EIN lookup, timeout, connection error, HTTP error, malformed JSON, missing fields, state filter | 13 |
| `test_identity_resolution.py` | exact EIN, exact name, name+state, ambiguous, not_found, missing fields, explainability | 10 |
| `test_intake_agent.py` | NL parsing, EIN override, markdown-fenced JSON, validation/parsing errors | 9 |
| `test_graph.py` | compiles, empty query, full pipeline (verified/ambiguous/not_found), EIN routing, state preservation | 9 |
| `test_charities_api.py` | verified/ambiguous/not_found/invalid/intake-error/lookup-error responses, no key leakage | 9 |
| `test_streamlit_smoke.py` | real module import (not just AST parse), component syntax | 2 |
| `test_live_propublica.py` | live EIN lookup + live name search | 2 (gated) |
| Phase 1 files (`test_config`, `test_health`, `test_llm_provider`, `test_live_llm`) | unchanged, still passing | 19 |

Run: `pytest -q` → `83 passed, 3 skipped, 1 warning in ~3s`. The one
warning is Starlette's own `BlockingPortal` deprecation notice, unrelated
to AURA code (pre-existing from Phase 1).

## 13. Live Verification

Real external verification **was** performed in this session:

- **ProPublica (real network calls):**
  `RUN_LIVE_INTEGRATION_TESTS=true pytest tests/test_live_propublica.py -m live_integration`
  → **2 passed**. A real EIN lookup for `53-0196605` returned an
  organization whose name contains "red cross", and a real name search for
  "Red Cross" returned multiple results — confirming the client works
  against the live API, not just mocks.
- **FastAPI + Anthropic (real network call):** started `uvicorn
  app.main:app` and POSTed a real query to `/api/v1/charities/identify`
  with a syntactically-valid-but-fake Anthropic key. The request made a
  genuine round trip to Anthropic's servers, received a real HTTP 401, and
  AURA mapped it end-to-end through `AnthropicProvider` →
  `LLMAuthenticationError` → the `intake` node → the API route into a
  clean `400 {"error": "IntakeValidationError", "message": "Claude API
  authentication failed. Check server configuration."}` — with the fake
  key never appearing in the response or logs. This confirms the entire
  live request path (routing, dependency wiring, error mapping) works, up
  to the point where a real credential is required.
- **Not performed:** a full live happy-path Claude call (would require a
  real `ANTHROPIC_API_KEY`, which is not available in this execution
  environment — same limitation noted in `PHASE_1_REPORT.md`). The mocked
  `test_intake_agent.py` suite exercises the same code path.
- **Not performed:** `docker compose up --build` — Docker is not installed
  in this environment (same limitation as Phase 1).

## 14. Security Verification

- Grepped the full repository for `ANTHROPIC_API_KEY=<value>` and
  `sk-ant-...`-shaped strings: only fake test fixtures (`sk-ant-test-key`)
  and documentation placeholders were found.
- ProPublica requires no API key, so there are no new secrets to manage —
  confirmed no `PROPUBLICA_API_KEY`-shaped variable exists anywhere.
- `.env` remains gitignored and was never staged; confirmed via `git
  status` and `git ls-files` before finalizing.
- No API key appeared in logs or HTTP responses during the live
  Anthropic-401 test in §13 (explicitly asserted with a `grep` on the
  server log and by an automated test,
  `test_identify_never_leaks_api_key`).
- Every external response (ProPublica JSON) is validated before use;
  malformed/missing fields raise a clean error rather than propagating
  `None`s into fabricated output.
- Input validation exists at every boundary: `CharitySearchQuery` (max
  lengths, EIN format, state code), the intake agent (empty/oversized
  query, pre-LLM), and the FastAPI request model (`IdentifyRequest`,
  `min_length=1, max_length=500`).
- Timeouts exist on every ProPublica call (`PROPUBLICA_TIMEOUT`, default
  10s) and were already present on the Anthropic client from Phase 1.

## 15. Known Limitations

- Identity resolution is deterministic-only in Phase 2; the spec allows
  (but doesn't require) LLM-assisted semantic disambiguation for genuinely
  hard cases. This was deliberately deferred — a wrong "ambiguous"/"not
  found" is always safer than an LLM-invented tie-break, and the
  deterministic approach is simpler to test and audit. A later phase could
  add an optional Claude-assisted disambiguation step gated behind cases
  the deterministic scorer can't resolve.
- ProPublica's `/search.json` returns at most 25 results per page;
  `page` is exposed on the client but the graph currently only requests
  page 0. Fine for Phase 2's scope; a "load more" affordance could be
  added later if needed.
- The live Claude happy path (a real successful identification) was not
  verified end-to-end in this session due to lacking a real API key in
  this environment — only the mocked path and a real Claude *auth
  failure* round-trip were verified.
- Docker was not build-verified here (not installed in this environment),
  consistent with the Phase 1 report's same limitation.
- The Streamlit "Confirm selection" interaction for ambiguous results
  stores the chosen candidate in `st.session_state` for future phases to
  consume, but no later phase reads it yet (there is nothing to hand it to
  until Phase 3) — this is expected, not a bug.

## 16. Phase 3 Handoff

Phase 3 (Filing Intelligence) can now consume:

- A **verified organization identity** at `state["selected_organization"]`
  (a `dict` matching `OrganizationCandidate` — has `ein`, `name`, `city`,
  `state`, `classification`, etc.) whenever `state["identity_status"] ==
  "verified"`.
- The **EIN** specifically (`state["selected_organization"]["ein"]`,
  canonical `XX-XXXXXXX` form) — the natural key for fetching Form 990
  filings from ProPublica's `GET /organizations/{ein}.json`, which Phase 2
  already calls and which also returns `filings_with_data` /
  `filings_without_data` arrays (unused so far — Phase 2 only consumed the
  organization summary fields, not the filing data itself).
- **Where to add the next node:** in `app/agents/graph.py`, add a
  `filing_fetch` node and change the `resolve_identity` conditional edge's
  `"verified"` target from `END` to the new node's name (currently `{
  "verified": END, "ambiguous": END, "not_found": END }` in
  `build_graph()`) — the routing infrastructure already exists for this.
- **Where filing data should live in state:** `AuraState["filings"]`
  (already reserved, currently always `None`) — populate it with the raw
  or lightly-normalized `filings_with_data` list from ProPublica's
  organization-detail response.
- **Reuse, don't rebuild:** the existing `ProPublicaClient.get_organization()`
  call already fetches filing arrays as a side effect of Phase 2's EIN
  lookup — Phase 3 should extend `OrganizationCandidate`/add a
  `FilingRecord` schema and thread the already-fetched (or freshly
  re-fetched) filing data through, rather than writing a second ProPublica
  client.
- **Ambiguous/not_found handling:** Phase 3 has nothing to do when
  `identity_status` is `ambiguous` or `not_found` — those remain terminal
  states for the UI/API caller to handle (re-prompt the user), exactly as
  in Phase 2.

**Run tests:** `pytest` (full suite, no API calls) or
`RUN_LIVE_INTEGRATION_TESTS=true pytest -m live_integration` /
`RUN_LIVE_LLM_TEST=true pytest -m live_llm` for the live checks.

**Required environment variables:** unchanged from Phase 1
(`ANTHROPIC_API_KEY` required; `AURA_MODEL`, `AURA_MAX_TOKENS`,
`AURA_TEMPERATURE`, `APP_ENV`, `LOG_LEVEL` optional) plus new optional
`PROPUBLICA_TIMEOUT`.
