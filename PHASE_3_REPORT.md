# AURA — Phase 3 Report: Form 990 Filing Intelligence

## 1. Objective

Take the verified charity identity produced by Phase 2, retrieve its real
Form 990 filing evidence, parse it into trustworthy structured financial
facts, and hand that evidence cleanly to Phase 4 — with no fabricated
numbers, no financial ratios/scores, and no LLM involvement in numeric
extraction. Phase 1's and Phase 2's infrastructure (config, logging,
errors, Anthropic provider, FastAPI, Streamlit shell, LangGraph
foundation, identity resolution) was reused as-is; nothing working was
rebuilt.

**Baseline before this phase:** 86 tests collected, 83 passed, 3 skipped
(confirmed by running `pytest -q` before any Phase 3 code was written).

**Result: PHASE 3 PASS**

## 2. Architecture

```
resolve_identity ──(verified)──▶ filing_fetch ──▶ filing_select ──▶ filing_parse ──▶ END
       │
  (ambiguous/not_found)
       │
       ▼
      END
```

`filing_fetch`, `filing_select`, and `filing_parse` were added to the
existing LangGraph as three new nodes (`app/agents/graph.py`), reached only
when Phase 2's `resolve_identity` reports `identity_status == "verified"` —
an ambiguous or not-found identity never triggers a filing lookup, and a
missing EIN is treated as `insufficient_evidence` rather than guessed at
(defensive-only in practice, since a verified `OrganizationCandidate`
always carries a real EIN by construction). Each new node calls a
dedicated, LLM-free service:

- `app/services/filing_service.py` — fetch orchestration
- `app/services/filing_selection.py` — deterministic filing selection
- `app/services/form990_parser.py` — deterministic per-form-type parsing

All three are unit-tested independently of the graph, and the graph tests
verify the wiring between them.

## 3. Data Source Investigation (done before writing any code)

Per the instruction to verify the real source rather than assume it, I:

1. Fetched `https://projects.propublica.org/nonprofits/api` live and
   confirmed the base URL, `/search.json`, and
   `/organizations/{ein}.json` endpoints.
2. Fetched **real** organization-detail JSON for three different Form 990
   variants to see their actual field shapes: American Red Cross (Form
   990), a Little League chapter (Form 990-EZ), and the Gates Foundation
   Trust (Form 990-PF).
3. From that, determined empirically (not from memory) that:
   - `formtype` is a numeric code: **0 = Form 990, 1 = Form 990-EZ, 2 =
     Form 990-PF** — confirmed by finding real filers of each type.
   - `filings_with_data` (structured financial fields present) and
     `filings_without_data` (metadata only — e.g. a very recent filing
     ProPublica hasn't processed yet) are genuinely separate arrays, and a
     charity's *newest* filing is very often in the *without-data* array —
     the American Red Cross's own 2024 filing was exactly this case at the
     time of writing, which turned out to be a perfect real-world exercise
     of the "newest filing unusable → fall back to the next one" selection
     rule (see §10).
   - **Critically: ProPublica's structured extract does not expose a
     program/management/fundraising expense breakdown, grants
     received/paid, or a single combined salaries figure for Form 990** —
     only line-item components (e.g. `compnsatncurrofcr`,
     `othrsalwages`) that would need to be summed to approximate those
     figures. Per the explicit "never invent a number" rule, these target
     fields are left `null` rather than being reconstructed from a sum I
     can't attribute to a single reported line.
   - Form 990-EZ and Form 990-PF use **different raw field names** for
     concepts Form 990 also reports (e.g. net assets is `totnetassetend`
     on Form 990 but `totnetassetsend` on Form 990-EZ — note the extra
     "s"), and 990-PF reports some concepts under entirely different
     names with different accounting rules (e.g. `tfundnworth` "total
     fund/net worth" is 990-PF's closest analog to net assets, but is
     **not** mapped to `net_assets` in this project, since conflating the
     two would misrepresent what was actually reported — see §6/§12).
   - No API key is required; no documented rate limit; PDFs of the actual
     filing are linked via `pdf_url` for source transparency.
   - No `filing_date` (the date the IRS received the return) is exposed —
     only the tax period. `FilingRecord.filing_date` is therefore always
     `None`, honestly reflecting a source limitation rather than
     substituting ProPublica's unrelated "database last updated" timestamp.

I chose **ProPublica's structured API over PDF scraping** because it is
already the project's established, authoritative real-data source (from
Phase 2), returns clean JSON, requires no OCR/parsing risk, and — as
verified above — reliably reports the core top-line figures (revenue,
expenses, assets, liabilities) across all three form variants.

## 4. Filing Service (`app/services/filing_service.py`)

Thin orchestration layer: `fetch_filings(ein, client)` calls
`ProPublicaClient.get_organization_filings(ein)` (the new client method,
§ below) and raises `FilingNotFoundError` only when the EIN has no record
at all — an organization with zero filings but a real record is *not* an
error (that's `no_filing`, decided later by filing selection). Keeps the
LangGraph node free of any HTTP/response-shape knowledge.

## 5. ProPublica Client Extension (`app/services/propublica_client.py`)

Added `get_organization_filings(ein) -> (Optional[OrganizationCandidate],
list[FilingRecord])`, reusing the existing `_normalize_organization` helper
from Phase 2 rather than duplicating org-parsing logic. New behavior:

- **One safe retry on timeout** (infrastructure reliability, not agentic
  retry — a second identical request, not a different search strategy).
- HTTP 404 → `(None, [])`; other non-2xx → `FilingAPIHTTPError`; malformed
  JSON → `FilingMalformedResponseError`; connection failure →
  `FilingAPIConnectionError`.
- **Identity mismatch protection**: if the organization the source returns
  has a different EIN than requested, raises `FilingIdentityMismatchError`
  rather than silently accepting mismatched data; individual filing
  records whose own `ein` field disagrees with the requested EIN are
  dropped (logged, not fatal) rather than trusted.
- Records missing a tax period entirely are dropped (can't be identified).

## 6. Filing & Evidence Schemas (`app/schemas/filing.py`)

- **`FilingRecord`** — `filing_id` (derived from EIN + tax period — a
  real composite key, not fabricated), `ein`, `tax_period`, `filing_year`,
  `form_type` (`"990"`/`"990-EZ"`/`"990-PF"`/`"unknown"`),
  `form_type_code`, `filing_date` (always `None` — see §3), `source`,
  `source_url`, `document_url` (the real PDF link when present),
  `available` (structured data present or metadata-only), a factual
  `freshness_status`, and `raw_metadata` (the full original record, for
  provenance and for the parser to read).
- **`FinancialEvidence`** — exactly the fields requested (`total_revenue`,
  `total_expenses`, `program_service_expenses`,
  `management_general_expenses`, `fundraising_expenses`, `total_assets`,
  `total_liabilities`, `net_assets`, `contributions`, `grants_received`,
  `grants_paid`, `salaries_compensation`), plus `source`, `source_url`,
  `extraction_method`, `fields_available`, `fields_missing`, and `notes`
  (explaining *why* a field is missing, e.g. a form-type limitation).
  **No `extraction_confidence` numeric score was added** — deliberately:
  every value here is either an exact structured figure or `None`, so a
  fabricated confidence percentage would violate the same
  "never invent a number" principle this whole phase is built around.
- **`FilingSelectionResult`** — `status`, `selected_filing`,
  `available_filings`, `selection_reason` (always a human-readable string,
  never silent).

## 7. Identity Resolution — unchanged

Phase 2's `identity_resolution.py` was **not modified**. Phase 3 only reads
`state["selected_organization"]["ein"]`, which Phase 2 already guarantees
is present and real once `identity_status == "verified"`.

## 8. Filing Selection (`app/services/filing_selection.py`)

Deterministic, no Claude call. Order of preference:

1. No filings at all → `no_filing`.
2. Filings exist but none have structured data → `unusable_filing`.
3. Usable filings exist but none have a recognized form type →
   `unsupported_form`.
4. Otherwise: the most recent usable, recognized-type filing is selected.
   If a *newer* filing exists but isn't usable yet, that fact is named
   explicitly in `selection_reason` (e.g. *"The most recent filing on
   record (tax year 2024) has no structured financial data available yet;
   selected the next most recent usable Form 990 filing instead (tax year
   2023)."*) — this exact scenario was verified live against the real
   American Red Cross data (§13), not just a synthetic test.

## 9. Form 990 Parsing (`app/services/form990_parser.py`)

Three separate, explicit field-mapping tables — one per form type — built
directly from the live data inspected in §3, plus a generic fallback for
an unrecognized `formtype` code:

| Target field | Form 990 | Form 990-EZ | Form 990-PF |
|---|---|---|---|
| total_revenue | `totrevenue` | `totrevenue` | `totrevenue` |
| total_expenses | `totfuncexpns` | `totfuncexpns` | `totfuncexpns` |
| total_assets | `totassetsend` | `totassetsend` | `totassetsend` |
| total_liabilities | `totliabend` | `totliabend` | `totliabend` |
| net_assets | `totnetassetend` | `totnetassetsend` | *(not mapped — see §3)* |
| contributions | `totcntrbgfts` | `totcntrbs` | `grscontrgifts` |
| grants_paid | *(not available)* | *(not available)* | `contrpdpbks` |
| salaries_compensation | *(not available)* | *(not available)* | `compofficers` |
| program/mgmt/fundraising expenses, grants_received | *(not available on any form — see §3)* | | |

Values are coerced to whole-dollar `int` (numeric or numeric-string
sources), with unparseable values becoming `None` rather than raising.
A reported `0` (e.g. Gates Foundation Trust pays its officers `$0`) is
correctly kept as `0` and marked *available* — not conflated with a
missing field. Every field either extracted or attempted-but-unavailable
is recorded in `fields_available`/`fields_missing`.

## 10. Filing Age / Freshness

`freshness_status` is computed purely from `current_year - filing_year`:
`recent` (0-1 years old), `aging` (2-3 years), `outdated` (4+ years),
`unknown` (no year available). This is surfaced as a fact in both the API
response and the Streamlit filing card — it is never used to imply
"healthy" or "risky," and no code path in Phase 3 computes or displays
such a judgment.

## 11. LangGraph Integration

`AuraState` gained `selected_filing`, `filing_status`,
`filing_selection_reason`, `financial_evidence`,
`financial_evidence_status`, and `filing_errors`, and the previously
*reserved-but-unused* `filings` field is now genuinely populated. **Every
Phase 1 and Phase 2 field is unchanged** — `charity_name`, `ein`,
`organization`, `financial_metrics`, `news_items`, `evidence`,
`confidence`, `retry_count`, and `final_verdict` remain reserved and
`None`, asserted directly by
`test_state_preserves_user_query_and_reserved_fields_across_pipeline`.

Conditional routing: `resolve_identity` now routes `"verified"` to
`filing_fetch` and everything else straight to `END` (Phase 2's
ambiguous/not_found tests were updated to assert `filing_status` is never
set in those cases — filing retrieval genuinely never runs for an
unverified identity). `filing_fetch` routes to `END` only on a hard
system failure; a legitimate "no filings on record" is *not* treated as a
failure — it flows into `filing_select`, which correctly reports
`no_filing`.

## 12. FastAPI Endpoint

`POST /api/v1/charities/{ein}/filings` (`app/api/routes/filings.py`),
registered on the existing `app.main` app — no second `FastAPI()` instance.
Because this endpoint takes an EIN directly (no natural-language
understanding needed), it calls the filing services directly rather than
running the full LangGraph, which is built around interpreting free text —
this avoids pointlessly re-deriving an EIN the caller already supplied. A
malformed EIN returns 400 (`InvalidEINError`, new); every filing-domain
failure maps to its own status code via the existing `AuraError`
exception-handler pattern (404 not found, 502 for bad/malformed upstream
responses, 504 for timeout, 500 for a parse failure).

## 13. Live Verification

**Performed, with real network calls:**

- `POST /api/v1/charities/53-0196605/filings` against a live `uvicorn`
  process returned `filing_status: "selected"`, correctly explaining that
  the 2024 filing had no structured data yet and falling back to 2023 —
  the exact "newest unusable" branch, observed on real data, not
  contrived. `total_revenue` came back as a real 11-digit figure;
  `program_service_expenses` and friends correctly came back `null` with
  explanatory `fields_missing`/`notes`.
- Tested a genuinely invalid EIN path (`not-an-ein`) → clean 400.
- **Found and documented a real data-quality quirk while testing 404
  handling**: ProPublica's registry contains literal placeholder
  `"Unknown Organization"` records at EIN `000000000` and `999999999`
  (each with several old, metadata-only filings) — these are **not**
  errors in AURA; the client correctly reports them as `unusable_filing`,
  which is the truthful outcome. A genuinely unassigned EIN
  (`01-0000001`) was found and confirmed to produce a real ProPublica 404,
  which AURA correctly maps to `404 FILING_NOT_FOUND`.
- `RUN_LIVE_INTEGRATION_TESTS=true pytest -m live_integration` → **3
  passed**, including a new end-to-end `fetch → select → parse` test
  against the real API (`test_live_filing_pipeline_end_to_end`).
- Verified Streamlit starts headless and serves `HTTP 200` with all new
  components imported; manually exercised `graph.stream(...)` end-to-end
  with fakes to confirm the exact per-node event shape the UI consumes.

**Not performed:** a full live happy-path run of `/api/v1/charities/identify`
followed by `/filings` using a **real** Anthropic key — this environment has
no real `ANTHROPIC_API_KEY` available. I did confirm (as in Phase 2) that a
syntactically-valid-but-fake key round-trips a real 401 from Anthropic
cleanly through the whole error chain with no key leakage. **If you have a
real Anthropic API key, add it to your local `.env` and let me know — I can
then re-run a genuine end-to-end live check of the full
`intake → ... → filing_parse` pipeline in one request.**

**Not performed:** `docker compose up --build` — Docker is not installed in
this environment (same limitation noted in Phase 1 and Phase 2).

## 14. Security Verification

- Grepped the full repository for `ANTHROPIC_API_KEY=<value>` and
  `sk-ant-...`-shaped strings: only fake test fixtures and documentation
  placeholders were found.
- ProPublica's filing endpoint requires no credentials, so there is
  nothing new to protect there.
- No API key appeared in any live server log or HTTP response during
  testing (checked with `grep` on the raw log, and asserted by
  `test_filings_response_never_leaks_api_key`).
- Every new external response is validated before use (missing
  `organization`/filings fields, non-list filing arrays, and unparseable
  amounts all degrade to `None`/empty rather than propagating garbage).
- Input validation: EIN format is checked before any network call
  (`InvalidEINError` for anything that isn't 9 digits).
- Timeouts exist on every filing HTTP call (reuses `PROPUBLICA_TIMEOUT`),
  with one safe retry on timeout only (not a different search strategy —
  no Phase 7 agentic retry logic was introduced).
- No raw stack trace is ever returned to a client; all new error types are
  `AuraError` subclasses caught by the existing centralized handler.

## 15. Known Limitations

- **Program/management/fundraising expense breakdown, grants received,
  and combined salaries are unavailable for Form 990 and Form 990-EZ** —
  not a bug, but a genuine limitation of ProPublica's structured API
  (verified live, §3). A future phase could add real PDF/XML parsing to
  recover these, but that is out of Phase 3's scope and carries real
  extraction-risk that the deterministic-only design here was built to
  avoid.
- `net_assets` is intentionally left `null` for Form 990-PF rather than
  substituting the foundation's differently-defined `tfundnworth`
  ("total fund/net worth") figure — a deliberate accuracy choice, not an
  oversight.
- `filing_date` (the actual IRS filing/received date) is never populated —
  ProPublica's API doesn't expose it, only the tax period.
- Filing retrieval makes a second HTTP call to the same
  `/organizations/{ein}.json` endpoint Phase 2 may have already called
  during identity resolution. When Phase 2 resolved via EIN,
  `charity_lookup` already fetched the organization once for identity
  purposes; `filing_fetch` fetches again for filing data. This keeps the
  two phases fully decoupled at a small efficiency cost, and is noted as
  a future optimization rather than fixed now.
- A full live happy-path (`identify` → `filings`, real Claude + real
  ProPublica in one flow) was not run end-to-end in this session — see §13.
- Docker was not build-verified here (not installed in this environment).

## 16. Phase 4 Handoff

Phase 4 (Financial Health Engine) can now consume:

- **`state["financial_evidence"]`** (a dict matching `FinancialEvidence`)
  whenever `state["financial_evidence_status"] == "available"` — contains
  `total_revenue`, `total_expenses`, `total_assets`, `total_liabilities`,
  and (form-type-dependent) `net_assets`/`contributions`/`grants_paid`/
  `salaries_compensation`, each either a real `int` or `None`.
- **`fields_available`/`fields_missing`** on that same evidence object —
  Phase 4 should check these before computing any ratio (e.g. don't
  compute a program-expense ratio when `program_service_expenses` is
  `None` for every form type in this dataset — it always will be, per
  §3/§15 — a ratio requiring it should be reported as "cannot be
  calculated from available data," not silently skipped or defaulted).
- **`state["selected_filing"]`** for the filing's own metadata (tax year,
  form type, source document URL) to attach to any computed metric for
  traceability.
- **Where to add the next node:** in `app/agents/graph.py`, add a
  `financial_health` (or similarly named) node and change `filing_parse`'s
  edge from `graph.add_edge("filing_parse", END)` to point at the new
  node instead, ending that node's own routing at `END`.
- **What Phase 4 must NOT do:** re-fetch or re-parse filing data (already
  done and traceable in state) or call Claude for numeric computation —
  all ratio/score logic should be deterministic Python over the
  `financial_evidence` dict already in state, consistent with the pattern
  established in Phases 2 and 3.
- **Ambiguous/not_found/no-evidence handling:** if
  `financial_evidence_status` is `"unavailable"` or `"error"`, Phase 4 has
  nothing to compute and should report that plainly (not fabricate a
  score) — exactly as Phase 3 itself never fabricates a missing figure.

**Run tests:** `pytest` (full suite, no API calls) or
`RUN_LIVE_INTEGRATION_TESTS=true pytest -m live_integration` /
`RUN_LIVE_LLM_TEST=true pytest -m live_llm` for the live checks.

**Test count:** 133 collected (130 passed + 3 skipped by default;
4 skipped counting the new live filing-pipeline test). All skips are
gated behind explicit opt-in environment variables.

**Required environment variables:** unchanged from Phase 2
(`ANTHROPIC_API_KEY` required; `AURA_MODEL`, `AURA_MAX_TOKENS`,
`AURA_TEMPERATURE`, `APP_ENV`, `LOG_LEVEL`, `PROPUBLICA_TIMEOUT` optional).
No new environment variables were introduced in Phase 3 — ProPublica's
filing endpoint needs no credentials.
