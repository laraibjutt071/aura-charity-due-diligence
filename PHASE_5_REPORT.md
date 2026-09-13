# AURA — Phase 5 Report: Recent News & External Evidence Investigation

## Status

**PASS**

## Objective

Given a verified charity from Phase 2, search for recent external news and
convert relevant articles into structured, source-traceable evidence — and
stop there. Phase 5 does not combine financial evidence, metrics, and news
into a judgment; it hands Phase 6 four independent, factual evidence
streams (identity, filing, metrics, news) with nothing editorialized.

## Baseline

Confirmed by running `pytest -q` before writing any Phase 5 code:

```
Collected: 159
Passed:    153
Skipped:   6
Failed:    0
```

This matched `PHASE_4_REPORT.md` exactly, and the actual code (graph.py,
schemas, services) was read directly rather than assumed from the report
before any change was made.

## News Provider

**NewsAPI.org**, `/v2/everything` endpoint. Verified against the live,
current documentation (`https://newsapi.org/docs/endpoints/everything`,
`/docs/errors`, `/pricing`) before writing any integration code — field
names, error codes, and free-tier limits below are quoted from that
documentation, not recalled from training data.

- **Base URL:** `https://newsapi.org/v2`
- **Auth:** `apiKey` query parameter.
- **Query params used:** `q` (quoted exact-phrase organization name),
  `from`/`to` (ISO date range), `sortBy=publishedAt`, `language=en`,
  `pageSize`.
- **Response fields consumed:** `status`, `articles[].source.name`,
  `.author`, `.title`, `.description`, `.url`, `.urlToImage`,
  `.publishedAt`.
- **Free "Developer" plan limits (verified):** 100 requests/day; articles
  searchable **up to one month old**; development/testing use only (not
  production); 24-hour publication delay; CORS limited to localhost.
- **Documented error codes:** `apiKeyMissing`/`apiKeyInvalid`/
  `apiKeyDisabled` (401), `parametersMissing`/`parameterInvalid` (400),
  `rateLimited` (429), `unexpectedError` (500) — all mapped to distinct
  AURA exception types (`app/core/errors.py`).
- **No API key hardcoded anywhere** — read only from `NEWS_API_KEY` via
  `app/core/config.py`, which is **optional** (unlike `ANTHROPIC_API_KEY`):
  a missing key produces a clean `status: "failed"` investigation result,
  not a startup crash, since Phases 1-4 must keep working without it.

Chosen over scraping (explicitly disallowed) and over providers without a
usable free tier or with retired/unclear APIs (e.g. Bing News Search,
which has been retired). No new dependency was needed — `httpx` (already
in `requirements.txt` since Phase 1) is reused.

## Configuration

| Variable | Required | Default | Notes |
|---|---|---|---|
| `NEWS_API_KEY` | No | unset | Missing key → clean `"failed"` status, not a crash. |
| `NEWS_TIMEOUT` | No | `10.0` | Seconds before a NewsAPI.org call times out. |
| `NEWS_LOOKBACK_DAYS` | No | `30` | Chosen to match the free tier's actual one-month search limit — see below. |

Also fixed an oversight found while updating `.env.example`: `PROPUBLICA_TIMEOUT`
and `RUN_LIVE_INTEGRATION_TESTS` (both introduced in Phases 2-3) had never
actually been added to `.env.example`, despite being documented in the
README and used by the config/tests. Added them alongside the new Phase 5
variables.

## Search Strategy

`app/services/news_investigation.py::build_search_query()` builds exactly
`"<verified organization name>"` (quoted, for NewsAPI's exact-phrase
matching) — nothing else. No LLM is asked to invent search terms; no
`"charity"`/`"nonprofit"` qualifier is appended, since that could exclude
genuinely relevant coverage that doesn't happen to use those words. The
date window is `[today - NEWS_LOOKBACK_DAYS, today]`. Exactly **one**
search request is made per investigation — no pagination loop, no
alternate query on failure or empty results (that is explicitly Phase 7's
job). A single timeout is not retried at this layer (unlike Phase 3's
filing fetch) since NewsAPI.org's 100-requests/day free-tier ceiling makes
even one extra retry meaningfully costly; a timeout is reported as
`"failed"` immediately.

## Relevance

`app/services/news_relevance.py::score_relevance()` — fully deterministic,
no LLM:

1. Exact organization name found in the article **title** → `strong_match`.
2. Exact name found in the **description**, corroborated by the
   organization's **city** appearing in the text → `strong_match`.
3. Exact name found in the description alone (no location corroboration)
   → `probable_match`.
4. ≥80% of the organization name's significant words appear in the
   combined title+description (no exact phrase) → `probable_match`.
5. 40-80% word overlap → `weak_match`.
6. Below that → `unrelated`.

Only `strong_match`/`probable_match` articles are promoted to
`NewsEvidence`; `weak_match`/`unrelated` ones are counted in
`articles_found` but never attached as if they were about the verified
charity. This was specifically tested against a *different, real*
organization that shares two of four name words with the verified one
("Red Cross of Central Ohio" vs. the verified "American National Red
Cross") — correctly scores `weak_match`, not attached as evidence
(`test_news_relevance.py::test_partial_token_overlap_is_weak_match`). A
2-letter state code is deliberately **not** text-matched (too many false
positives from common short words); only the organization's city is used
as a location signal.

**Bug caught during testing:** an exact-phrase match in the description
trivially implies 100% word overlap, which initially made the
"corroborated by location" condition redundant (it always fired
regardless of location). Fixed so location match is the sole corroborating
signal for description-only matches — verified by
`test_exact_name_in_description_alone_is_probable_match`.

## Deduplication

`app/services/news_dedup.py::deduplicate_articles()` treats two articles
as duplicates if they share **any** of: (1) canonical URL (query
string/fragment stripped), (2) normalized title + publisher, or (3)
normalized title + publication date (catches a wire-service story
reprinted verbatim by a different outlet on the same day). The first
occurrence in input order is kept. Articles with merely *similar* (not
identical-after-normalizing) titles are never merged — verified by
`test_different_articles_with_similar_but_not_identical_titles_are_kept`.

## Evidence Model

`app/schemas/news.py` deliberately separates two objects:

- **`NewsArticle`** — a fact: exactly what NewsAPI.org reported (title,
  description, publisher, author, published_at, url, image_url), plus
  `retrieved_at`/`search_query` for provenance. A record missing a title
  or URL is dropped entirely, never displayed with placeholders.
- **`NewsEvidence`** — AURA's classification layered *on top of* an
  article: `claim_type` (14-value enum: lawsuit, regulatory_action,
  investigation, fraud_allegation, financial_misconduct,
  executive_misconduct, governance_issue, fundraising_issue,
  financial_issue, operational_issue, scandal, positive_development,
  award, program_development, other), `evidence_status` (7-value enum:
  reported_allegation, reported_event, official_action, court_ruling,
  regulatory_finding, organizational_statement, unknown), `match_status`,
  `freshness`/`age_days` (factual, `very_recent` ≤7d / `recent` ≤30d /
  `older` >30d — never interpreted as risk), and `evidence_notes`
  disclosing that classification is keyword-based, not authoritative.

## Allegation Handling

This is the phase's most safety-critical piece.
`app/services/news_classification.py::classify_evidence_status()` checks,
in order: court-ruling language → `court_ruling`; regulatory language →
`regulatory_finding`; **allegation language** ("accused of", "alleged",
"claims that", etc.) → `reported_allegation`; organizational-statement
language → `organizational_statement`; otherwise a plain factual report
→ `reported_event`, or `unknown` if the claim type itself couldn't be
determined. **The schema has no "confirmed_*" status at all** — this is a
structural guard, not just a behavioral one. The exact case from the spec
("Charity X was accused of financial misconduct") is a dedicated test:
`test_accusation_stays_an_allegation_not_a_confirmed_fact` asserts
`claim_type == "financial_misconduct"` and
`evidence_status == "reported_allegation"`.

## LangGraph

```
intake
 ↓
charity_lookup
 ↓
resolve_identity
 ↓ (verified only; ambiguous/not_found → END directly, unchanged from Phase 3/4)
filing_fetch
 ↓
filing_select
 ↓
filing_parse
 ↓
financial_health
 ↓
news_investigation
 ↓
END
```

`news_investigation` (`app/agents/graph.py`) reads
`state["selected_organization"]` (name, EIN, city), calls
`investigate_news()`, and populates the previously-reserved `news_items`
field (now holding the deduplicated article list) plus new fields:
`news_evidence`, `news_investigation` (the full result object),
`news_status`, `news_errors`, `news_search_metadata`. **Every Phase 1-4
field is preserved** — `organization`, `evidence`, `confidence`,
`retry_count`, `final_verdict` remain reserved/`None`, and `filings`/
`financial_metrics` remain populated exactly as Phase 3/4 left them,
asserted directly in
`test_state_preserves_user_query_and_reserved_fields_across_pipeline`.
Since `news_investigation` only runs after the verified branch already
reached `financial_health`, no new conditional routing was needed for the
verified/ambiguous/not_found split — that gating already existed at
`resolve_identity`. `build_graph()` gained an optional `news_client`
injection parameter, matching the existing `llm_provider`/
`propublica_client` pattern.

**Bug caught during testing:** the node's fallback to real settings
(`get_settings().news_lookback_days`) was initially called
*unconditionally*, even when a fake `news_client` was injected for tests
— breaking every existing Phase 2-4 graph test that doesn't set
`ANTHROPIC_API_KEY`. Fixed so settings are read only when no client is
injected (mirroring how `_default_client()`/`_default_provider()` already
work for the other nodes).

## FastAPI

`POST /api/v1/charities/{ein}/news` (`app/api/routes/news.py`), registered
on the existing `app.main` app (now version `0.5.0`). Takes an EIN
directly, looks up the organization's verified name via the existing
Phase 2 `ProPublicaClient.get_organization()` (never invents a name to
search for), then calls the same `investigate_news()` the graph node
calls. Returns `404` (`OrganizationNotFoundError`, new) if the EIN has no
record at all; `400` for a malformed EIN; otherwise `200` with a
structured `NewsInvestigationResponse` whose `status` field itself
communicates `completed`/`no_results`/`partial`/`failed` — a failed
search is a well-formed 200 response with `status: "failed"`, not a
generic 5xx, so callers get the same structured contract either way.

## Streamlit

`ui/components/news_card.py` renders one article as a card: claim-type
badge, evidence-status label (color-coded neutrally — amber for
allegation/official-finding language, gray for plain reports; never
red/green "risk" coding), publisher + date, the supporting text verbatim
from the article, a relevance label, and a real "Read source →" link
(never a fabricated URL). `ui/components/news_timeline.py` provides the
three outcome states verbatim per the spec's required wording distinction
("No relevant recent news found... This does not mean no controversy
exists" vs. "News investigation unavailable... could not complete") plus
a partial-result state. `ui/streamlit_app.py`'s live investigation stream
now reports the `news_investigation` node's actual status
("✓ News evidence ready (N relevant article(s))" / "✓ No relevant recent
news found" / "⚠ Partial news investigation" / "✗ <real error>") — no
`time.sleep()`, no simulated progress; manually verified end-to-end
against `graph.stream(...)` with fakes to confirm the exact event shape
the UI consumes.

## Testing

```
Collected: 223
Passed:    216
Skipped:   7
Failed:    0
```

| File | Focus | Count |
|---|---|---|
| `test_news_search.py` | success, no key, empty results, missing title/url/date, "[Removed]" placeholder, timeout, connection error, HTTP 400/401/403/429/500, malformed JSON, error-in-200-body, missing `articles` field, param/date verification | 18 |
| `test_news_relevance.py` | exact title/description match, location corroboration, token-overlap tiers, unrelated-but-similar-name org, clearly unrelated, location-alone insufficient | 9 |
| `test_news_classification.py` | allegation-stays-allegation (the critical test), regulatory finding, court ruling, organizational statement, ordinary/positive reports, lawsuit, investigation, award, unknown/other | 10 |
| `test_news_dedup.py` | identical URL, same title+publisher, syndicated same-title+date, similar-but-distinct titles kept, fully distinct articles kept, first-occurrence-kept, empty input, case/punctuation-insensitive URL dedup | 8 |
| `test_news_investigation.py` | query building, completed/no_results/failed status semantics, not-configured, search-window correctness, mixed relevant/irrelevant filtering, query recorded | 10 |
| `test_news_api.py` | completed/no_results/failed responses, 404/400, no key leakage, allegation status surfaced correctly through the API | 7 |
| `test_graph.py` (extended) | `news_investigation` reached only after verified identity; `news_no_results`/`news_completed`/`news_failed` end states; ambiguous/not_found skip news entirely; reserved-field preservation | 11 (was 10) |
| `test_live_news.py` (new, gated) | live NewsAPI.org search — see Live Verification | 1 (skipped here) |

Run: `pytest -q` → `216 passed, 7 skipped, 1 warning in ~6s`.

## Live Verification

**Live-verified (real network calls, no NewsAPI.org key needed):**

- Started `uvicorn app.main:app` and POSTed to
  `/api/v1/charities/53-0196605/news` with `NEWS_API_KEY` unset. The
  request made a **real ProPublica call** (correctly resolved
  `organization_name: "American National Red Cross"`), then correctly
  produced `status: "failed"`, `errors: ["News search is not
  configured."]` — a clean HTTP 200 with a structured failure, not a
  crash and not a false "no controversy."
- Regression-checked `/filings`, `/financial-metrics`, and `/identify`
  (auth-failure path) against the same live server — all unaffected by
  the Phase 5 changes.
- `RUN_LIVE_INTEGRATION_TESTS=true pytest -m live_integration` → the 5
  existing ProPublica live tests still pass; `test_live_news.py` **skips**
  with the explicit reason `"NEWS_API_KEY is not set - live NewsAPI.org
  test requires a real key"`.

**Not performed — stated honestly:** a live search against the real
NewsAPI.org API. **This environment has no `NEWS_API_KEY`.** No live
NewsAPI.org verification occurred; the mocked `test_news_search.py` suite
(18 tests, built directly from NewsAPI.org's live documentation) is the
only coverage of the actual HTTP contract. If you obtain a free key from
https://newsapi.org/register and add it to `.env` as `NEWS_API_KEY=...`,
`test_live_news.py` will run for real — I did not fabricate or assume a
result in its place.

**Not performed:** `docker compose up --build` — Docker is not installed
in this environment (consistent with every prior phase's report).

## Security

- Grepped the full repository for `ANTHROPIC_API_KEY=<value>`,
  `NEWS_API_KEY=<value>`, and `sk-ant-...`-shaped strings: only fake test
  fixtures and documentation placeholders were found.
- `NEWS_API_KEY` is read exclusively via `app/core/config.py`
  (`SecretStr`, same pattern as `ANTHROPIC_API_KEY`); never logged (log
  lines mention only counts/status, never the key or raw query results
  beyond article counts); never appears in any error message (`AuraError`
  subclasses carry only static, secret-free `user_message` strings).
- Verified no key appeared in the live server's log or in any HTTP
  response during manual testing (`grep` on the raw log came back empty;
  also asserted by `test_news_response_never_leaks_api_key`).
- `.env` remains gitignored; `.env.example` contains `NEWS_API_KEY`
  commented out with a placeholder instruction only.
- Every external response is validated before use (missing `articles`
  field, non-2xx status, unparseable JSON, and individual malformed
  article records all degrade to a clean error or a dropped record —
  never a crash or fabricated data).

## Known Limitations

- **No live NewsAPI.org verification was possible in this environment**
  (no API key) — see "Live Verification" above. The integration was built
  directly from live documentation and is covered by 18 mocked HTTP tests,
  but the real end-to-end request/response cycle has not been exercised.
- Claim-type and evidence-status classification is a **deterministic
  keyword heuristic**, explicitly not a legal or authoritative
  determination (disclosed in every `NewsEvidence.evidence_notes`). It can
  misclassify genuinely ambiguous or unusually-worded coverage; Phase 6's
  deeper evidence evaluation is expected to build on top of this, not
  replace the underlying facts.
- NewsAPI.org's free "Developer" plan caps search history at ~30 days
  regardless of `NEWS_LOOKBACK_DAYS` — a higher configured value will not
  retrieve older articles without a paid plan.
- Only a single page (`pageSize` up to 100, no pagination loop) is
  requested per investigation, by design (see "Search Strategy") — this
  is a deliberate Phase 5 scope boundary, not an oversight.
- A full live happy-path across all four evidence streams (`identify` →
  `filings` → `financial-metrics` → `news`, real Claude + real ProPublica
  + real NewsAPI.org in one flow) was not run end-to-end in this session,
  since two of the three required real credentials are unavailable here.
- Docker was not build-verified here (not installed in this environment).

## Phase 6 Handoff

Phase 6 (Evidence Critic Agent) can now consume, all in the same
LangGraph state:

- `state["selected_organization"]` — verified identity (Phase 2).
- `state["selected_filing"]` / `state["financial_evidence"]` — Form 990
  evidence (Phase 3), available whenever `financial_evidence_status ==
  "available"`.
- `state["financial_metrics"]` — deterministic ratios (Phase 4), available
  whenever `financial_metrics_status` is `"calculated"` or `"partial"`;
  check each metric's own `calculation_status` before using its `value`.
- `state["news_investigation"]` (the full `NewsInvestigationResult`),
  `state["news_evidence"]` (list of classified `NewsEvidence`), and
  `state["news_items"]` (every deduplicated article, including ones that
  scored `weak_match`/`unrelated` and were excluded from evidence — useful
  if the critic wants to see what was searched, not just what qualified).
  Check `state["news_status"]` first: `"completed"` means real evidence
  may be present; `"no_results"` means the search worked but found
  nothing relevant; `"failed"`/`"partial"` mean the critic should treat
  news evidence as incomplete/unavailable, not as "no controversy."
- **Where to add the next node:** in `app/agents/graph.py`, add a
  `critic` (or similarly named) node and change
  `graph.add_edge("news_investigation", END)` to point at it instead,
  ending that node's own routing at `END`.
- **What Phase 6 must NOT do:** re-run the news search, recompute
  financial metrics, or call ProPublica/NewsAPI.org again — all of that
  evidence already exists in state, fully traceable to its source. The
  critic's job is to *evaluate* (sufficiency, recency, relevance,
  conflicts, trustworthiness) the evidence already assembled by Phases
  2-5, not to gather more of it (that remains Phase 7's job) or to issue
  a verdict (Phase 8's job).
