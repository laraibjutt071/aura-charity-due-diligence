# AURA — Phase 7 Report: Agentic Investigation & Self-Correction Loop

## Status

**PASS**

## Objective

Turn the linear evidence pipeline that Phase 6 ended at `evidence_critic`
into a bounded, self-correcting agentic loop:
`evidence_critic → retry_decision → investigation_action → evidence_critic → ...`.
When the Critic finds the evidence wanting, deterministic Python (never
Claude) decides whether one more safe, allowlisted investigation action
is justified, executes it by reusing existing Phase 3/5 services, and
re-assesses. The loop terminates on sufficient evidence, a hard retry
bound, or no safe action remaining — never by looping forever, never by
executing anything outside a closed allowlist, and never by producing a
final verdict, donation recommendation, or risk score (still Phase 8+).

## Baseline

Confirmed by running `pytest -q` before writing any Phase 7 code, and by
reading the actual current implementation (`graph.py`, `errors.py`,
`config.py`, `evidence_critic.py`, `critic.py`) rather than trusting the
Phase 6 report's prose alone:

```
Collected: 254
Passed:    246
Skipped:   8
Failed:    0
```

This matched `PHASE_6_REPORT.md` exactly.

## Files Changed

**New:** `app/schemas/investigation.py`, `app/services/investigation_planner.py`,
`app/services/investigation_actions.py`, `app/api/routes/investigate.py`,
`ui/components/investigation_card.py`, `tests/test_investigation_planner.py`,
`tests/test_investigation_actions.py`, `tests/test_investigation_loop.py`,
`tests/test_investigate_api.py`, `PHASE_7_REPORT.md`

**Modified:** `app/agents/graph.py` (new `AuraState` fields, two new node
factories, the loop-back edge), `app/core/config.py`
(`aura_max_investigation_retries`), `app/core/errors.py`
(`InvestigationError`, `InvalidInvestigationActionError`,
`InvestigationIdentityMismatchError`), `app/main.py` (register the new
router, bump version to `0.7.0`), `tests/test_graph.py` (3 existing tests
updated for the new post-Critic terminal states), `tests/test_streamlit_smoke.py`
(fixed a latent Windows/cp1252 `read_text()` encoding bug this phase's
emoji happened to expose), `ui/streamlit_app.py`, `ui/components/activity.py`,
`.env.example`, `README.md`

## Agentic Loop Architecture

```
evidence_critic
      │
      ▼
retry_decision  ── deterministic Python only; reads CriticAssessment's
      │             structured enum fields, never free text as an instruction
      │
      ├─(sufficient / max retries / no safe action / critic unavailable)──▶ END
      │
      └─(action_selected)──▶ investigation_action ──▶ evidence_critic (loop back)
```

`retry_decision` (`_make_retry_decision_node` in `app/agents/graph.py`)
never calls Claude and never executes anything itself — it only reads
`state["critic_assessment"]` (validated as a `CriticAssessment`) and
`state["retry_count"]`/`investigation_history`, and returns one of four
outcomes: `completed` (evidence sufficient), `max_retries_reached`,
`stopped` (no safe action, or the critic itself is unavailable), or
`action_selected`. `investigation_action` (`_make_investigation_action_node`)
executes exactly the one action `retry_decision` selected, then routes
back to `evidence_critic` unconditionally — the graph re-assesses fresh
evidence with a new Critic call every time, never trusting a stale
assessment.

## Retry Decision Architecture

`app/services/investigation_planner.py::select_investigation_action()` is
a **pure function** — no I/O, no LLM call, fully unit-testable on its
own (`tests/test_investigation_planner.py`, 14 tests). It takes the
validated `CriticAssessment`, the current graph state, and the
`investigation_history` so far, and returns one `InvestigationAction`.
Priority order (highest first):

1. `identity_consistency` is `uncertain`/`weak` → `verify_identity_context`
2. financial evidence is `unavailable`/`error`, or the selected filing is
   `outdated` → `fetch_additional_filing`
3. the news search itself genuinely `failed` (not merely empty) →
   `search_recent_news` (retry the same search once)
4. `evidence_status` is `conflicting_evidence`, or the news search found
   nothing relevant → `broaden_news_search`
5. nothing safe left to try → `stop`

Each candidate is skipped if its action type already appears in
`investigation_history` — this is the project's duplicate-action
prevention rule (simple, and a hard guarantee against infinite loops,
chosen over more elaborate per-parameter fingerprinting).
`CriticAssessment.recommended_next_investigation`'s free text is never
parsed or executed as an instruction — it is only used as a soft signal
to label the returned action's `source` as `critic_recommendation` vs.
`deterministic_fallback` for observability.

## Investigation Action Schema

`app/schemas/investigation.py`:

- `InvestigationActionType = Literal["fetch_additional_filing", "search_recent_news", "broaden_news_search", "verify_identity_context", "stop"]`
- `InvestigationAction`: `action_type`, `reason`, `target`, `priority`,
  `source`, `parameters` — constructed **only** by
  `select_investigation_action()`; there is no field an LLM output could
  fill in that would expand what AURA is capable of doing.
- `InvestigationActionResult`: `action_type`, `attempt`, `status`
  (`InvestigationActionStatus`), `reason`, `evidence_count_before/after`,
  `evidence_added`, `result_summary`, `error`, `executed_at`.
- `InvestigationLoopSummary`: the `POST .../investigate` response body.

## Allowed Actions

| Action | What it does | Reuses |
|---|---|---|
| `fetch_additional_filing` | Re-fetches the filing list for the verified EIN and re-selects/parses/re-computes metrics if a different filing is found | `fetch_filings`, `select_filing`, `parse_financial_evidence`, `compute_financial_metrics` (Phase 3/4) |
| `search_recent_news` | Retries the exact same news search once (for a genuine tool failure) | `investigate_news` (Phase 5) |
| `broaden_news_search` | Re-runs the news search with a doubled lookback window (capped at 90 days) | `investigate_news` (Phase 5) |
| `verify_identity_context` | Re-confirms the verified organization via `get_organization(verified_ein)` | `ProPublicaClient` (Phase 2/3) |
| `stop` | No-op — the loop's own terminal signal | — |

**No second ProPublica or NewsAPI.org client was created, and no
arbitrary URL/shell/code execution exists anywhere in
`app/services/investigation_actions.py`.** An action type outside this
allowlist cannot even be constructed — pydantic's `Literal` validation
rejects it, proven directly by
`test_unrecognized_action_type_is_never_constructible`.

## Retry Guard

`AURA_MAX_INVESTIGATION_RETRIES` (new `Settings` field, default `2`,
range 0–10) hard-bounds additional investigation actions after the
initial Critic call, so an investigation makes **at most 3 Critic calls
total** (1 initial + `max_retries`). Combined with the duplicate-action
rule above (at most 5 distinct action types exist, so the history-based
skip alone would also terminate), the loop is guaranteed to terminate
regardless of what the Critic reports. `build_graph()` accepts an
optional `max_investigation_retries` override (used by tests); it falls
back to `get_settings().aura_max_investigation_retries` at node-execution
time (never at compile time), consistent with every other lazily-built
dependency in this file.

## Filing Retry Behavior

`_fetch_additional_filing` re-runs `fetch_filings()` + `select_filing()`
against the live registry. If the newly selected filing has the same
`filing_id` as the one already in state, or none is found at all, the
result is `no_new_evidence` (not `failed` — the tool worked, there just
wasn't anything different). Only a genuinely different filing produces
`executed`, with `evidence_added: 1` and fresh `financial_evidence`/
`financial_metrics` merged into state.

## News Retry Behavior

`search_recent_news` reuses the exact prior `lookback_days` from
`state["news_investigation"]["search_window"]` (an infrastructure retry
of the identical query — appropriate only after a genuine `failed`
status). `broaden_news_search` doubles that window, capped at 90 days.
Both funnel through a shared `_run_news_search()` helper that compares
`len(news_evidence)` before/after and classifies the result as `executed`
(new articles found) or `no_new_evidence` (search succeeded, nothing new)
— never silently converting "found nothing" into "found something."

## Evidence Verification

Every `InvestigationActionResult.status` is one of `executed` (genuine
new evidence), `no_new_evidence` (ran successfully, found nothing new),
`failed` (a real tool error — the underlying `AuraError.user_message` is
preserved in `error`, never hidden), or `blocked` (reserved for an
allowlist rejection). `execute_action()` catches `AuraError` from every
reused service internally and converts it to a `failed` result rather
than letting it propagate — **a single failed action never crashes the
investigation loop.**

## Duplicate Action Prevention

`_already_attempted()` in `investigation_planner.py` checks
`investigation_history` for a matching `action_type` before that
candidate can be selected again. `test_action_already_attempted_is_never_selected_again`
and `test_loop_never_repeats_the_same_action_type` (an end-to-end graph
test using a scripted Critic that always reports `needs_more_evidence`)
both confirm no action type executes twice in one investigation, and
that the loop still safely stops at the retry bound rather than cycling.

## Identity Safety

Every action operates strictly on `state["selected_organization"]["ein"]`
— the EIN Phase 2 already verified. `verify_identity_context` explicitly
re-confirms that exact EIN and raises `InvestigationIdentityMismatchError`
(defensive; should be unreachable since `get_organization` is keyed by
the requested EIN) if the source ever returned a different organization
— the verified identity is never silently switched.
`test_verify_identity_context_raises_on_ein_mismatch` and
`test_verified_organization_ein_never_changes_across_the_loop` cover this
directly.

## Prompt Injection Protection

Unchanged from Phase 6 and re-verified here: article text reaches Claude
only as JSON data inside the Critic's user message, never concatenated
into the system prompt. Phase 7 adds no new place where untrusted text
reaches an LLM — the investigation actions themselves never call Claude
at all (only `evidence_critic`, re-run each loop iteration, does).

## Error Handling

- `InvestigationError` (502, base class), `InvalidInvestigationActionError`
  (400, allowlist rejection backstop), `InvestigationIdentityMismatchError`
  (502, identity-safety backstop) added to `app/core/errors.py`, following
  the exact existing pattern (`status_code`, secret-free `user_message`,
  `error_code`).
- `retry_decision` treats `critic_status != "completed"` as an immediate,
  safe `stopped` outcome — it never guesses at a missing assessment.
- `investigation_action_node` catches both `RuntimeError` (misconfiguration)
  and `AuraError` from `execute_action()` and folds them into
  `state["retry_errors"]` and `retry_count`, never crashing the graph.
- The FastAPI endpoint treats a Critic failure (initial or mid-loop) as a
  normal `200` with `critic_status: "unavailable"` / `retry_status: "stopped"`
  — consistent with Phase 6's `evidence-assessment` endpoint's own
  precedent — rather than a `5xx`.

## API Endpoint

`POST /api/v1/charities/{ein}/investigate` (`app/api/routes/investigate.py`,
registered on `app.main`, now version `0.7.0`). Takes an EIN directly,
following the established Phase 3–6 precedent (`filings.py`, `metrics.py`,
`news.py`, `evidence_assessment.py`) of composing services directly
rather than invoking the natural-language-only LangGraph entrypoint. It
reuses the **exact same** `select_investigation_action()` and
`execute_action()` functions the graph nodes use — only the loop
control-flow glue (a plain `while` loop) is duplicated between the
graph's cyclic edges and this endpoint, since a bare EIN endpoint has no
natural LangGraph entry point (the graph always starts at `intake`,
which requires a `user_query`). Response: `InvestigationLoopSummary` —
`critic_status`, `critic_assessment`, `retry_count`, `max_retries`,
`retry_status`, `retry_reason`, `investigation_history`,
`investigation_complete`. `404` for an unknown EIN, `400` for a malformed
one — unchanged from every earlier EIN-based endpoint.

## Streamlit UI

`ui/components/investigation_card.py`: `render_investigation_history()`
(one card per attempted action — action label, status, result summary,
and the reason it was selected) and `render_investigation_summary()` (how
the loop ended and how many of the possible retries were used). No
"safe to donate," "risk," "score," or "verdict" language anywhere —
checked directly by `test_investigate_never_contains_donation_or_risk_language`
and the graph-level `test_no_donation_or_risk_language_anywhere_in_investigation_state`.
`ui/streamlit_app.py`'s live `graph.stream(...)` loop now reports
`retry_decision`'s and `investigation_action`'s real per-node status
("🔁 Self-correction: investigating further (fetch_additional_filing)" /
"✓ fetch_additional_filing: new evidence found" / "✗ ... action
failed") and the `evidence_critic` line now shows which attempt number
is running once a retry is underway — all sourced directly from real
`graph.stream()` events, no `time.sleep()` or simulated delay anywhere.
`ui/components/activity.py`'s placeholder step list renamed its
Phase 1-era "Evidence Check" placeholder to "Self-Correction Loop" (the
two steps after it, "Verification" and "Final Verdict," remain reserved,
unrendered placeholders for Phase 8+, exactly as before).

## Test Results

```
Collected: 296
Passed:    288
Skipped:   8
Failed:    0
```

| File | Focus | Count |
|---|---|---|
| `test_investigation_planner.py` (new) | priority order end-to-end, sufficient→stop short-circuit, every candidate individually, priority ordering between competing conditions, no-safe-action→stop, duplicate-action exclusion, allowlist membership of every returned action, `source` field correctness | 14 |
| `test_investigation_actions.py` (new) | each action's `executed`/`no_new_evidence`/`failed`/`skipped` classification, identity-mismatch safety raise, tool-error containment (never propagates), lookback-window doubling and capping, allowlist enforced structurally | 17 |
| `test_investigation_loop.py` (new) | end-to-end graph loop with a *sequenced* (not static) fake Critic proving genuine iteration and termination on newly-sufficient evidence, no action type repeats before hitting the retry bound, EIN never changes across the loop, `max_investigation_retries` override works, Phase 1-6 state fully preserved through the loop, no donation/risk language anywhere in final state | 6 |
| `test_investigate_api.py` (new) | immediate stop on sufficient evidence, retries to the max-retries bound, critic-unavailable → clean stopped response, 404/400, no key leakage, no donation/risk language | 7 |
| `test_graph.py` (3 updated) | the 3 tests whose fixed `DEFAULT_CRITIC_PAYLOAD` (`needs_more_evidence`) now drives the loop instead of terminating at the Critic — updated to assert the new terminal `retry_status`/`investigation_history`, not to weaken any prior assertion (every original Phase 2-6 assertion in these tests is unchanged) | 11 (unchanged count) |
| `test_streamlit_smoke.py` (1 fixed) | fixed a pre-existing Windows-only bug (`Path.read_text()` without an explicit encoding decodes as cp1252 on this machine, not UTF-8) that this phase's 🔁 emoji happened to trigger — not a Phase 7 behavior test, a genuine cross-platform correctness fix | 2 (unchanged count) |

Run: `pytest -q` → `288 passed, 8 skipped, 1 warning in ~10s`.

**Regression note on `test_graph.py`:** three tests failed immediately
after wiring the loop (`evidence_critic` no longer terminates the graph),
exactly as anticipated before writing any test code, since their shared
`DEFAULT_CRITIC_PAYLOAD` reports `needs_more_evidence` — a status that
now legitimately drives the loop instead of ending the run. Each was
updated to assert the *new, correct* terminal state (traced by hand from
the actual `select_investigation_action()` priority order against each
test's fixture data, then confirmed against real log output before
finalizing the assertions) — no assertion was weakened or removed.

## Manual Verification

**Live-verified (real network calls):**

- Started `uvicorn app.main:app` with a syntactically-valid-but-fake
  `ANTHROPIC_API_KEY` and no `NEWS_API_KEY` (this environment has neither
  a real Anthropic key nor a NewsAPI.org key), then `POST`ed to
  `/api/v1/charities/53-0196605/investigate`. The request made a **real**
  ProPublica lookup (`American National Red Cross`, 24 filings retrieved
  from the live registry, filing parsed to 6 available / 6 missing
  fields), correctly reported `NewsNotConfiguredError` for news (no key
  configured — the same honest Phase 5 finding every prior phase's live
  test has reported), then made a **genuine round trip to Anthropic's
  servers**, received a real HTTP 401, and mapped it cleanly to
  `critic_status: "unavailable"`, `retry_status: "stopped"`,
  `investigation_history: []` — a clean `200`, not a crash.
- Grepped the raw server log for `sk-ant`, `api_key`, `Authorization`,
  `Bearer`: **zero matches** — no key leakage anywhere in the log output
  from this live call.
- `/health` regression-checked on the same live server — unaffected by
  Phase 7 (`{"status": "ok", "service": "aura-api"}`).

**Live Claude test: SKIPPED — no API key configured.** This environment
has no real `ANTHROPIC_API_KEY`, so the loop's genuine multi-retry
behavior (Critic actually reasoning "needs more evidence" → action →
Critic actually reasoning "sufficient") could not be observed against a
live model — only against the deterministic fakes in
`test_investigation_loop.py`, which prove the *mechanism* (routing,
bounding, deduplication, state updates) is correct independent of what
any particular Critic response says. This is the same pre-existing
limitation every prior phase's report has documented for Claude-dependent
live behavior.

**Not performed:** `docker compose up --build` — Docker is not installed
in this environment (consistent with every prior phase's report).

## Security Verification

- Grepped every changed and new file for `sk-ant-[a-zA-Z0-9]`,
  `api[_-]?key\s*=\s*['"]`, `Authorization:`, and `Bearer [a-zA-Z0-9]`:
  only expected test fixtures (`"sk-ant-test-key"` in
  `test_graph.py`/`test_investigate_api.py`, itself asserted to never
  leak into a response body) were found.
- `.env` (created transiently for the live verification above, containing
  only a fake key) was deleted after use and confirmed absent from
  `git status`; `.gitignore` already covers it (`git check` confirmed
  `.env` is gitignored before the live server was ever started).
- No new secret or credential was introduced — every investigation action
  reuses the existing `ProPublicaClient`/`NewsSearchClient`/`AnthropicProvider`
  exclusively via their existing `Settings`-derived construction paths.
- No authorization header or raw provider credential is ever included in
  any exception's `user_message`, including the two new Phase 7 error
  classes.

## Known Limitations

- **No live multi-iteration Critic behavior was observed in this
  environment** (no real API key) — the loop's mechanism (routing,
  bounding, deduplication) is proven correct by the sequenced-fake tests
  in `test_investigation_loop.py`, but whether a real Claude Critic's
  *reasoning* about when evidence is genuinely sufficient behaves
  sensibly has not been observed live in this session.
- Duplicate-action prevention is per action-type, not per
  action-type-plus-parameters — a deliberate simplicity/safety tradeoff
  (see `investigation_planner.py` docstring); a more granular scheme was
  judged unnecessary given the small, fixed allowlist.
- `fetch_additional_filing`'s "different filing" check compares only
  `filing_id`; it does not attempt to detect a filing that is
  byte-identical under a different ID (not observed as a real
  possibility in ProPublica's data model).
- Docker was not build-verified here (not installed in this environment).

## Phase 8 Handoff

Phase 8 (Verdict) can now consume:

- **`state["investigation_history"]`** — a full, ordered audit trail of
  every action attempted, its status, and why it was selected, whenever
  `state["investigation_complete"]` is `True`.
- **The final `state["critic_assessment"]`** — the *last* Critic
  assessment produced by the loop (post-retry, if any retries ran),
  exactly as `state["critic_status"] == "completed"` would indicate.
- **`state["retry_status"]`/`retry_reason`** — how the loop concluded
  (`completed`, `max_retries_reached`, or `stopped`), which Phase 8 will
  likely want to fold into its own confidence framing (e.g. a verdict
  reached after `max_retries_reached` might reasonably be presented with
  lower confidence than one reached via `completed`).
- **Where to add the next node:** in `app/agents/graph.py`, add a
  verdict-producing node and change the `retry_decision → END` edges to
  route through it instead (the loop-back edge `investigation_action →
  evidence_critic` is unaffected).
- **What Phase 8 must NOT do:** treat `retry_status: "stopped"` (no safe
  action found) as equivalent to `"completed"` (evidence genuinely
  sufficient) without accounting for the difference — they are distinct
  outcomes for a reason. It also must not have Claude decide the verdict
  schema's own routing/formatting; the project's established pattern
  (Phases 2-7) is that Claude produces structured content, Python decides
  control flow.
- **What Phase 8 should NOT expect:** the investigation loop to have
  exhausted every conceivable avenue — it is bounded by design
  (`AURA_MAX_INVESTIGATION_RETRIES`) and by the fixed 5-action allowlist;
  a verdict built on this evidence should be framed with the honesty this
  project has maintained throughout, not as an exhaustive investigation.
