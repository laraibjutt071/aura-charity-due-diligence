# AURA — Phase 8 Report: Final Verdict & Explainability

## Status

**PASS**

## Objective

Transform the *final* evidence state Phase 7's bounded investigation loop
leaves behind into a transparent, source-grounded, explainable
due-diligence assessment - the first phase allowed to produce a
conclusion, but built so it can never claim more than the evidence
supports. The final output must explicitly communicate uncertainty,
missing evidence, conflicting evidence, and limitations - never a
guarantee, never a numeric risk/trust/safety score, and never a
donation instruction.

## Baseline

Confirmed by running `pytest -q` before writing any Phase 8 code, and by
reading the actual current implementation (`graph.py`, `errors.py`,
`evidence_critic.py`, `critic.py`, `investigate.py`) rather than trusting
the Phase 7 report's prose alone:

```
Collected: 296
Passed:    288
Skipped:   8
Failed:    0
```

This matched `PHASE_7_REPORT.md` exactly. (A stray `.env` left over from
manually demoing the Streamlit UI in the prior session initially caused 2
unrelated pre-existing test failures - `test_missing_api_key_raises_clear_error`
and `test_health_llm_missing_key_reports_not_configured` - by leaking a
fake key into `pydantic-settings`' direct `.env` read, bypassing
`monkeypatch.delenv`. This is the exact same class of environment
contamination documented in `PHASE_4_REPORT.md`; deleting the stray file
restored the clean 288/8/0 baseline before any Phase 8 code was written.)

## Files Changed

**New:** `app/schemas/verdict.py`, `app/services/evidence_catalog.py`,
`app/services/final_assessment.py`, `app/services/investigation_orchestrator.py`,
`app/api/routes/final_assessment.py`, `ui/components/verdict_card.py`,
`tests/test_evidence_catalog.py`, `tests/test_final_assessment.py`,
`tests/test_final_assessment_api.py`, `PHASE_8_REPORT.md`

**Modified:** `app/agents/graph.py` (new `AuraState` fields, one new node
factory, the `retry_decision -> final_assessment -> END` edge),
`app/core/errors.py` (`FinalAssessmentError`, `FinalAssessmentParsingError`,
`FinalAssessmentValidationError`), `app/api/routes/investigate.py`
(refactored to call the new shared orchestrator - no behavior change),
`app/main.py` (register the new router, bump version to `0.8.0`),
`tests/test_graph.py` (`FakeProvider` now also answers the Phase 8 final
assessment prompt; 4 existing tests' terminal-state assertions updated),
`tests/test_investigation_loop.py` (`SequencedCriticProvider` now also
answers the final assessment prompt; 4 existing tests' assertions
updated), `tests/test_investigate_api.py` (patches moved to the new
orchestrator module after the refactor), `ui/streamlit_app.py`,
`ui/components/activity.py`, `README.md`

## Architecture

```
evidence_critic
      |
      v
retry_decision  -- deterministic Python only; unchanged from Phase 7
      |
      +--(sufficient / max retries / no safe action / critic unavailable)--> final_assessment --> END
      |
      +--(action_selected)--> investigation_action --> evidence_critic (loop, unchanged)
```

`final_assessment` (`_make_final_assessment_node` in `app/agents/graph.py`)
is a new terminal node that runs **exactly once**, only after
`retry_decision` decides the Phase 7 loop is over - it can never run
inside the loop, and the loop-back edge `investigation_action ->
evidence_critic` is completely unchanged. This required exactly one edge
change from Phase 7's graph: `retry_decision`'s `"end"` branch, which
previously pointed straight at `END`, now points at `final_assessment`,
which itself points at `END`.

## FinalVerdict Schema

`app/schemas/verdict.py::FinalVerdict`: `verdict` (`favorable` /
`caution` / `significant_concerns` / `insufficient_evidence`),
`confidence` (`high`/`medium`/`low` - **in the assessment itself**,
never in the organization, mirroring Phase 6's `CriticAssessment.confidence`
pattern), `summary`, `key_reasons`/`positive_indicators`/`concerns` (each
a list of `{text, evidence_refs: list[str]}`), `limitations`,
`unresolved_questions`, `evidence_coverage`, `investigated_sources`,
`investigation_attempts`, plus `model`/`generated_at` provenance stamped
on after validation (never supplied by Claude). **There is no field
anywhere in this schema - required or optional - that could express a
numeric risk/trust/safety/donation score**; verified directly by
`test_final_verdict_schema_has_no_numeric_score_field`.

## FinalEvidencePacket

`app/services/final_assessment.py::build_final_evidence_packet()` trims
state exactly like Phase 6's `build_evidence_packet()` (organization,
filing, financial evidence/metrics, news evidence), and adds: a trimmed
`critic_assessment` (only when `critic_status == "completed"` - **never**
a stand-in for a critic assessment that doesn't exist), the full
`investigation_history`, the retry outcome (`retry_status`, `retry_reason`,
`retry_count`, `max_retries`), and the Phase 8 `evidence_catalog`. No API
keys, credentials, or raw provider metadata are included - the same
cost-control/privacy posture as Phase 6's packet. Every meaningful
distinction (`not_calculable`, `null`, `no_results`, `reported_allegation`,
`regulatory_finding`, `court_ruling`, `organizational_statement`) passes
through unchanged - verified directly by
`test_packet_preserves_not_calculable_metric` and
`test_packet_preserves_reported_allegation_status`.

## Evidence-Reference Catalog

`app/services/evidence_catalog.py::build_evidence_catalog()` is a pure,
no-I/O function that assigns a deterministic ID to every piece of
already-verified evidence: `ORG-001`, `FILING-001`, `FIN-001`,
`NEWS-001`, `NEWS-002`, ..., `CRITIC-001`, `INVESTIGATION-001`, ... -
exactly the "AURA decides identifiers, Claude only reasons over them"
principle `investigation_planner.py` already established for Phase 7
actions. Claude may only *cite* an ID from this catalog inside
`evidence_refs` - there was no pre-existing stable evidence-ID system
anywhere in Phases 2-7 to reuse (checked directly: `FilingRecord.filing_id`
and `NewsArticle.article_id` are source-provided identifiers for their
own record, not a citation scheme), so this is a genuinely new,
minimal system introduced for Phase 8 specifically. 9 dedicated tests
(`tests/test_evidence_catalog.py`) cover empty state, each reference
type individually, ordering, and ID uniqueness.

## Final Assessment Service

`app/services/final_assessment.py::generate_final_assessment()` mirrors
`evidence_critic.py::assess_evidence()`'s architecture exactly:

```
build_final_evidence_packet()  -- trims state + builds the evidence catalog
        |
        v
generate_final_assessment()
        |
        v
provider.invoke(packet_json, system=_SYSTEM_PROMPT)  -- existing AnthropicProvider
        |
        v
extract_json_object()  -- same shared helper Phase 2/6 already use
        |
        v
FinalVerdict(**extracted)  -- pydantic schema validation
        |
        v
_find_unsupported_references()  -- evidence_id/URL/EIN cross-check against the packet
        |
        v
two deterministic safety overrides (see below)
        |
        v
FinalVerdict (trusted) -> LangGraph state / API response
```

No second Anthropic client: the graph node reuses the exact same
`llm_provider` slot `build_graph()` already threads through `intake` and
`evidence_critic`; the API endpoint constructs its own
`AnthropicProvider(settings)` the same way every other endpoint does.
Model/token/temperature configuration is entirely inherited from
existing `AURA_MODEL`/`AURA_MAX_TOKENS`/`AURA_TEMPERATURE` settings - no
new model ID was introduced.

## Safety Gate (Deterministic Validation)

Two independent layers, both mandatory before a verdict is trusted -
identical in spirit to Phase 6's two-layer trust model:

1. **Schema validation** - an invalid `verdict`/`confidence` enum value
   or a missing required field raises `FinalAssessmentValidationError`;
   the verdict is discarded, not coerced or partially accepted. Covered
   by `test_invalid_verdict_enum_rejected` and
   `test_missing_required_field_rejected`.
2. **Evidence-reference validation** - `_find_unsupported_references()`
   checks every `evidence_refs` entry in `key_reasons`/
   `positive_indicators`/`concerns` against the supplied catalog's IDs,
   and scans all free text (`summary`, `evidence_coverage`, `limitations`,
   `unresolved_questions`, and every reason/concern/indicator's `text`)
   for `https?://` URLs and `XX-XXXXXXX`-shaped EINs not present in the
   packet. Any unsupported reference discards the *entire* assessment
   (`FinalAssessmentValidationError`) - "prefer rejecting the whole
   malformed assessment over silently altering factual content," exactly
   as the Phase 8 spec requires. Covered by
   `test_hallucinated_evidence_id_rejected`, `test_hallucinated_url_rejected`,
   `test_hallucinated_ein_rejected`, and their legitimate-reference
   counterparts (`test_legitimate_evidence_id_accepted`,
   `test_legitimate_supplied_url_accepted`, `test_legitimate_verified_ein_accepted`).

This cannot catch every conceivable fabrication (e.g. a subtly wrong
dollar figure restated in prose, or an invented filing year that isn't a
URL or EIN pattern) - the same honestly-documented limit Phase 6's
report already stated for URLs/EINs specifically.

## Verdict Categories

Documented in both `app/schemas/verdict.py`'s docstrings and the final
assessment system prompt (rule 7):

| Verdict | Meaning | Explicitly NOT |
|---|---|---|
| `favorable` | Available evidence does not reveal significant concerns within the scope investigated. | "Guaranteed safe," "fraud-free," "definitely donate." |
| `caution` | Evidence contains limitations, moderate concerns, or unresolved issues worth considering. | A verdict of wrongdoing. |
| `significant_concerns` | Evidence contains substantial, source-supported concerns. | "Criminal" or "fraudulent" unless an authoritative source explicitly establishes that. |
| `insufficient_evidence` | Available evidence is not sufficient to responsibly reach a stronger conclusion. | A failure state - this is the deliberately favored default under uncertainty. |

## Confidence Semantics

`confidence` means "confidence that **this assessment** is well
supported by the evidence supplied" - explicitly documented in the
schema docstring and system prompt rule 8, mirroring Phase 6's identical
guard for `CriticAssessment.confidence`. It is never a probability that
the organization itself is trustworthy, and there is no numeric score
anywhere it could be conflated with one.

## Allegation Handling

System prompt rule 3 requires preserving the exact
`reported_allegation`/`court_ruling`/`regulatory_finding`/
`organizational_statement`/`reported_event` distinction already present
in the supplied news evidence (unchanged from Phase 6, since the
underlying news evidence itself is unchanged) - never describing an
allegation as proven. `test_packet_preserves_reported_allegation_status`
confirms the packet itself never loses this distinction before Claude
even sees it.

## Conflict Handling

System prompt rule 5 requires explicitly acknowledging a
`conflicting_evidence` status from the Critic rather than silently
resolving it in either direction - AURA does not pre-compute conflict
resolution deterministically (the same reasoning Phase 6's report gave:
genuine conflict adjudication requires semantic understanding this
project reserves for the LLM layer, verified only by the packet
faithfully preserving the conflict for Claude to reason over).

## Insufficient Evidence Safety Rule

Two deterministic overrides, both driven by the Critic's own prior
judgment rather than a new heuristic - deliberately narrower than every
trigger condition the original spec brainstormed, since only these two
are unambiguous, mechanically checkable, and don't risk silently
overruling a legitimate Claude judgment call:

1. **Critic never completed** (`critic_status != "completed"`): Claude is
   **never even asked** for a final assessment. `generate_final_assessment()`
   returns a deterministic `insufficient_evidence` verdict directly in
   Python - zero LLM calls, verified by
   `test_critic_unavailable_produces_deterministic_insufficient_evidence_without_calling_claude`
   asserting a call-counting fake provider is never invoked.
2. **Critic's own final judgment was `insufficient_evidence`**: if Claude
   nonetheless proposes `favorable`/`caution`/`significant_concerns`, the
   verdict is overridden back to `insufficient_evidence` and a limitation
   note is appended explaining why - verified by
   `test_critic_insufficient_evidence_overrides_claude_favorable_verdict`.
   `test_critic_insufficient_evidence_does_not_override_claudes_own_insufficient_verdict`
   confirms no spurious override note is added when Claude already agreed.

Other spec-suggested triggers (identity not verified, "major evidence
fields unavailable" as a standalone condition) are not separately
enforced as hard overrides - identity verification is already
structurally guaranteed before `final_assessment` can run (see "Identity
Safety" below), and a genuinely evidence-starved investigation should
already surface as the Critic's own `insufficient_evidence` judgment,
which override #2 already handles. This is documented here rather than
silently assumed.

## LangGraph Integration

New `AuraState` fields (Phase 8 block): `final_verdict` (the previously
Phase-1-reserved placeholder, now genuinely populated as a dict matching
`FinalVerdict` rather than its original `str` type), `final_assessment_status`
(`"completed"`/`"unavailable"`), `final_assessment_errors`,
`evidence_catalog`. `_make_final_assessment_node` builds the packet,
calls `generate_final_assessment()`, and maps any `RuntimeError`
(misconfiguration) or `AuraError` (including `FinalAssessmentError` and
the reused `LLM*` errors) to `final_assessment_status: "unavailable"` -
never crashing the graph. **Every earlier field is preserved** -
`organization`, `evidence`, `confidence` remain reserved/`None`;
`filings`, `financial_metrics`, `news_items`, `critic_assessment`,
`investigation_history` remain populated exactly as Phases 3-7 left
them - asserted directly in the updated
`test_state_preserves_user_query_and_reserved_fields_across_pipeline`.

**Regression note (`test_graph.py`, `test_investigation_loop.py`):** four
tests in each file failed immediately after wiring `final_assessment` in
(the terminal `status` after the loop ends changed from
`investigation_completed`/`investigation_max_retries_reached`/
`investigation_stopped` to `final_assessment_completed`/
`final_assessment_unavailable`), exactly as anticipated before writing
any test code. Each fake `LLMProvider` fixture was extended to also
answer the Phase 8 system prompt (dispatching on `"Final Assessment
agent" in system`, following the exact same pattern Phase 7 used to
extend Phase 6's fixture for `"Evidence Critic" in system`), and each
affected assertion was updated to check the new terminal state - no
prior-phase assertion was weakened or removed; new Phase 8 assertions
were added alongside them.

## API Endpoint

`POST /api/v1/charities/{ein}/final-assessment`
(`app/api/routes/final_assessment.py`, registered on `app.main`, now
version `0.8.0`). Takes an EIN directly, following the established
Phase 3-7 precedent. Reuses **`app/services/investigation_orchestrator.py`**
- a new shared module extracted from Phase 7's `investigate.py` route
body during this phase, since both `/investigate` and `/final-assessment`
need the identical "assemble evidence, run the Critic, loop through
allowlisted actions" sequence. This refactor removes what would
otherwise have been the loop's control-flow glue duplicated a *third*
time (graph nodes, `/investigate`, `/final-assessment`); the underlying
decision/execution functions (`select_investigation_action`,
`execute_action`) were already, and remain, defined in exactly one place.
`tests/test_investigate_api.py`'s monkeypatches were updated to target
the new orchestrator module instead of the route module - a mechanical
consequence of the refactor, not a weakening (all 7 of that file's
original assertions are unchanged and still pass). A final-assessment
failure is returned as a **200** with `final_assessment_status:
"unavailable"` and the real error message - not a 5xx - since the
assembled evidence itself is still valid; `404` for an unknown EIN,
`400` for a malformed one, unchanged from every earlier EIN-based
endpoint.

## Streamlit UI

`ui/components/verdict_card.py`: a verdict card (category, confidence,
summary), evidence-linked key-reason/concern/positive-indicator cards
(each showing which `evidence_id`(s) it cites, resolved to a short title
via the returned `evidence_catalog`), a limitations list, an unresolved-
questions list, and an investigated-sources list. **No file in this
project's UI contains "100% safe," "guaranteed," "definitely donate,"
"fraud-free," or "zero risk"** - checked directly by
`test_final_assessment_never_guarantees_safety` (API-level) and the
existing donation-language sweeps. `ui/streamlit_app.py`'s live stream
now reports the `final_assessment` node's real status ("🔎 AURA is
preparing the final assessment..." → "✓ Final assessment complete
(favorable)" / "✗ <real error>"). `ui/components/activity.py`'s
placeholder step list dropped the never-implemented "Verification"
filler step (it never had real meaning in any phase) so the list now
ends at "Final Verdict," which Phase 8 genuinely implements - verified
manually against `graph.stream(...)`'s actual event shape with fakes.

## Test Results

```
Collected: 345
Passed:    337
Skipped:   8
Failed:    0
```

| File | Focus | Count |
|---|---|---|
| `test_evidence_catalog.py` (new) | empty state, each reference type individually (org/filing/financial/news/critic/investigation), sequential NEWS-/INVESTIGATION- numbering, full-state ordering, ID uniqueness | 9 |
| `test_final_assessment.py` (new) | all 4 verdict categories, all 3 confidence levels, exactly-one-call, JSON parsing failure, invalid enum, missing field, hallucinated evidence_id/URL/EIN rejected, legitimate references accepted, provenance stamped by Python (not trusted from Claude), investigated_sources/investigation_attempts stamped deterministically, no numeric score field, critic-unavailable safe fallback with zero Claude calls, critic's insufficient_evidence override (and non-override when Claude already agrees), LLM auth-error propagation, packet preservation of not_calculable/reported_allegation/critic-omission/investigation-history | 32 |
| `test_final_assessment_api.py` (new) | completed/unavailable responses, evidence catalog included, 404/400, no key leakage, no numeric-score language, no safety-guarantee language | 8 |
| `test_graph.py` (4 updated) | the 4 assertions whose terminal `status` changed once `final_assessment` follows the loop - each updated to the new `final_assessment_completed` state plus new Phase 8 assertions (`final_verdict`, `investigation_attempts`); every original Phase 2-7 assertion in these tests is unchanged | 11 (unchanged count) |
| `test_investigation_loop.py` (4 updated) | same terminal-state update, plus new assertions that `final_assessment_call_count == 1` and `final_verdict` reflects the scripted payload; the loop-iteration/duplicate-prevention/EIN-preservation logic these tests actually exercise is unchanged | 6 (unchanged count) |
| `test_investigate_api.py` (patches relocated) | mechanical consequence of extracting `investigation_orchestrator.py` - patches now target the orchestrator module; all 7 original assertions unchanged | 7 (unchanged count) |

Run: `pytest -q` → `337 passed, 8 skipped, 1 warning in ~13s`.

## Live Testing

**Live-verified (real network calls):**

- Started `uvicorn app.main:app` and POSTed to
  `/api/v1/charities/53-0196605/final-assessment` with a
  syntactically-valid-but-fake Anthropic key and no NewsAPI.org key. The
  request made a **real** ProPublica lookup (`American National Red
  Cross`, 24 filings retrieved, filing parsed to 6/6 fields), correctly
  reported `NewsNotConfiguredError` for news, then made a **genuine round
  trip to Anthropic's servers** for the Critic call, received a real HTTP
  401, and - because the Critic never completed - the deterministic
  safety rule fired: `final_assessment_status: "completed"`,
  `verdict: "insufficient_evidence"`, `model: null`, with **zero
  additional Claude calls** for the final assessment itself (confirmed in
  the server log: exactly one `"Invoking Claude"` line for the whole
  request, from the Critic attempt only).
- Grepped the raw server log for `sk-ant`, `api_key`, `Authorization`,
  `Bearer`: **zero matches**.
- Regression-checked `/investigate` and `/evidence-assessment` against
  the same live server after the orchestrator refactor - both unaffected
  (`critic_status: "unavailable"`, `retry_status: "stopped"` on
  `/investigate`; the identical error message on `/evidence-assessment`).
- Started `streamlit run ui/streamlit_app.py` with the same `.env` and
  confirmed the app serves (`200` on `http://localhost:8501`) and the
  smoke-test suite (`test_streamlit_app_imports_without_error`) passes -
  a genuine import, not just `ast.parse`, catching any broken component
  wiring.

**Live Claude test: SKIPPED — no API key configured.** This environment
has no real `ANTHROPIC_API_KEY`, so the final assessment's actual
*reasoning* quality (as opposed to AURA's own wrapper correctness) could
not be observed live - the same pre-existing limitation every prior
phase report has documented for Claude-dependent live behavior. The
32-test mocked `test_final_assessment.py` suite is the only coverage of
the parsing/validation/reference-checking/override logic itself.

**Manual Streamlit click-through:** not performed with a browser
automation tool (none is available in this environment) - limited to
confirming the app serves and imports cleanly, consistent with every
prior phase's documented limitation on interactive UI verification.

**Not performed:** `docker compose up --build` (Docker is not installed
in this environment) and `ruff check .` (ruff is not part of this
project's toolchain - confirmed absent from `requirements.txt` and with
no `pyproject.toml`/ruff config anywhere in the repo across Phases 1-7;
it was not silently added as a new dependency for this phase alone).
`pytest` is this project's established and fully-run verification tool.

## Security Verification

- Grepped every changed and new file for `sk-ant-[a-zA-Z0-9]`,
  `api[_-]?key\s*=\s*['"]`, `Authorization:`, and `Bearer [a-zA-Z0-9]`:
  only expected test fixtures (`"sk-ant-test-key"` in `test_graph.py`/
  `test_investigate_api.py`/`test_final_assessment_api.py`, each also
  asserted to never leak into a response body) were found.
- `.env` (created transiently for the live verification above, containing
  only a fake key) was deleted after each use and confirmed absent from
  `git status` before committing; `.gitignore` already covers it
  (confirmed before ever starting a live server).
- No new secret or credential was introduced - the final assessment
  reuses the existing `AnthropicProvider`/`Settings` path exclusively.
- No authorization header or raw provider credential is ever included in
  any exception's `user_message`, including the three new Phase 8 error
  classes.

## Known Limitations

- **No live Claude reasoning quality was observed in this environment**
  (no real API key) - the safety/validation *mechanism* is proven correct
  by the 32-test mocked suite, but whether a real Claude final assessment
  reasons well over ambiguous or conflicting evidence has not been
  observed live in this session.
- The evidence-reference validator catches invented `evidence_id`s, URLs,
  and EINs specifically - it does not (and cannot, without excessive
  false positives) catch every possible subtle factual distortion in
  free-text reasoning, such as a restated dollar figure that's subtly
  wrong or an invented filing year that isn't a URL/EIN pattern. This is
  the same class of limitation Phase 6's hallucination defense already
  documented.
- Only two deterministic safety overrides are enforced (critic
  unavailable; critic's own `insufficient_evidence` judgment) - broader
  triggers the original spec brainstormed (e.g. a standalone "major
  evidence fields unavailable" rule) are deliberately not separately
  hardcoded, reasoned through in "Insufficient Evidence Safety Rule"
  above.
- Docker was not build-verified here (not installed in this environment);
  `ruff` was not run (not part of this project's toolchain in any prior
  phase).
- No live, interactive Streamlit click-through with a browser automation
  tool was performed (none available in this environment) - the UI's
  correctness is verified via its smoke-test suite (real Python import)
  plus a live server response check, not a rendered-pixel screenshot.

## Phase 9 Handoff

Phase 9 (Advanced UI / full investigation dashboard / live agent trace)
can now consume:

- **`state["final_verdict"]`** (a dict matching `FinalVerdict`) whenever
  `state["final_assessment_status"] == "completed"` - the verdict
  category, confidence, source-linked reasons, limitations, and
  unresolved questions are all already structured and ready to render in
  a richer dashboard than the current single-page Streamlit flow.
- **`state["evidence_catalog"]`** - the full, ordered list of every
  citable evidence reference, useful for building a dedicated
  "sources" panel independent of the verdict card itself.
- **Every earlier evidence/decision stream** - `investigation_history`,
  `critic_assessment`, `retry_status`/`retry_reason`, and all Phase 2-5
  evidence fields - all still fully populated and unchanged by this
  phase.
- **What Phase 9 must NOT do:** re-run the final assessment itself as
  part of a UI refresh (it is designed to run exactly once per
  investigation, at real Claude-API cost); introduce a numeric
  score/rating anywhere in the dashboard (no schema field exists to
  source one from, and none should be invented at the UI layer either).
- **What Phase 9 should NOT expect:** `final_verdict` to exist for every
  investigation - `final_assessment_status` can legitimately be
  `"unavailable"`, and the UI must keep handling that gracefully rather
  than assuming a verdict is always present.
