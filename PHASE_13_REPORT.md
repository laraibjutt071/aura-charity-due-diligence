# AURA — Phase 13 Report: Premium UI, Prompt Library & Motion Design

## Status

**PASS**

## Baseline

Confirmed by running `pytest -q` before writing any Phase 13 code:

```
Collected: 684
Passed:    676
Skipped:   8
Failed:    0
Duration:  ~30-33s
```

This matched `PHASE_12_REPORT.md`'s final numbers exactly.

## Final Tests

```
Collected: 794
Passed:    786
Skipped:   8
Failed:    0
Duration:  ~40-43s
```

Run: `pytest -q` → `786 passed, 8 skipped, 1 warning`. **110 new tests**
(794 - 684), zero existing tests modified in behavior, zero skipped to
mask a failure.

| File | Tests | Focus |
|---|---|---|
| `test_prompt_library_schema.py` | 20 | Pydantic validation - rejects invalid id/category/length/newlines |
| `test_prompt_library_service.py` | 20 | Data integrity, search, category filtering, lookup |
| `test_prompt_library_security.py` | 12 (7 defs, one parametrized ×6) | No tool/system-prompt/URL references; adversarial templates stay inert text; AST-verified no `app.mcp` import |
| `test_prompt_library_ui.py` | 17 | `AppTest`-driven: search, filter, selection populates input, custom text unaffected, zero graph calls |
| `test_ui_css_design_system.py` | 19 | Reduced motion, tokens, required classes, responsive breakpoints, infinite-animation allowlist, no confetti |
| `test_investigation_pipeline_render.py` | 8 | Pure function unchanged; render never fabricates an "active" state for a terminal result |
| `test_premium_ui_components.py` | 12 | Not-calculable never 0; allegation neutrality; empty/error states honest; verdict has no score/confetti |
| `test_premium_ui_refresh_safety.py` | 2 | Full real-graph scenario: prompt use + search + filter + tabs + reruns → zero extra graph/LLM calls |

## Prompt Library

Implemented as a closed, versionable data layer, not a database:
`app/schemas/prompt_library.py` (`PromptTemplate`, `PromptCategory`
Literal) + `app/services/prompt_library.py` (`PROMPT_LIBRARY`: 18
prompts, one per meaningful use case, covering all 9 named categories -
Charity Investigation, Financial Analysis, Transparency Check, News &
Reputation, Governance, Filing Analysis, Evidence Review, Donation Due
Diligence, Custom Investigation) + `ui/components/prompt_library.py`
(Streamlit rendering). Search matches title/description/tags
case-insensitively; category filtering is exact-match; both compose
with AND semantics. Copy-to-clipboard uses Streamlit's native `st.code()`
icon rather than custom JS. "Use this prompt" stages text via
`st.session_state["aura_pending_prompt"]` and calls `st.rerun()` so the
populated field is visible immediately (verified necessary: without the
explicit rerun, `apply_pending_prompt()` - which must run before
`render_investigation_form()` instantiates its widget - would only see
the pending value on some LATER, unrelated rerun, not the same click).
`{charity}` placeholders always render as a visible, editable
`[charity name]` marker - never a silently-invented real organization.

**Security**: a template can only ever become the same free-text
`user_query` a manually-typed request already is. Verified structurally,
not just asserted: `test_mcp_tool_allowlist_is_not_reachable_from_prompt_library_code`
AST-parses both new modules and confirms neither imports `app.mcp` at
all; `test_no_shipped_prompt_references_a_tool_name`/`..._system_instructions_or_secrets`
grep every shipped prompt's text; a parametrized adversarial test feeds
six malicious "templates" (tool-invocation attempts, instruction
overrides, a SQL-injection-style string, an env-var-setting attempt)
through the real schema and confirms they round-trip as inert data, with
no special code path bypassed.

## UI Redesign

`ui/components/header.py` became a premium hero (wordmark, "Investigate
before you donate." tagline, supporting line, capability pill row, env
badge). `ui/components/investigation_form.py` gained a labeled input
card and inline validation feedback for an empty submission (behavior
unchanged - still returns `None` unless a non-empty query was actually
submitted). `ui/components/verdict_card.py`'s main card is the intended
"strongest visual moment": a verdict-colored glow class
(`glow-favorable`/`glow-caution`/`glow-significant_concerns`/
`glow-insufficient_evidence`), never a celebratory effect. Evidence,
news, and evidence-catalog cards gained hover elevation and per-type
icons (including a new `source_verification` group label for Phase 11's
MCP evidence, previously ungrouped in the catalog panel - a real,
if minor, presentation gap this phase closed). Financial metric tiles
gained a `title`-attribute tooltip explaining *why* a value is "Not
calculable," never a fabricated number.

## Animation System

Documented exhaustively in `UI_GUIDE.md`. Every animation is either a
one-shot entrance/reveal (`aura-fade-in`, `aura-verdict-reveal`,
`aura-check-reveal`, `aura-underline-grow`, the `aura-stagger-1..6`
sequence capped at 6 cards / ~50ms apart) or one of exactly two reviewed,
state-gated `infinite` animations: `aura-pulse` (the active pipeline
node only) and `aura-hero-drift` (a barely-perceptible ambient
background wash). `test_every_infinite_animation_is_an_explicitly_allowed_one`
mechanically enforces this allowlist against the actual stylesheet -
any future PR adding an unreviewed looping animation fails CI, not just
code review.

## Scroll Animations

**Not implemented as true `IntersectionObserver`/scroll-linked
JavaScript reveals - and this is a deliberate, documented decision, not
an oversight.** Investigated directly this phase: Streamlit's
`st.markdown(unsafe_allow_html=True)` never executes an injected
`<script>` tag (browser-level behavior for `innerHTML`-equivalent
insertion, not a Streamlit-specific limitation), and
`st.components.v1.html` renders in a sandboxed iframe that cannot
observe the parent document's scroll position without a fragile,
Streamlit-internals-dependent cross-frame hack. Building on either would
have meant either fabricating an animation that doesn't actually run, or
depending on undocumented internals likely to break on a Streamlit
upgrade - both worse than the honest alternative. Instead, every "reveal"
effect uses a one-shot CSS entrance animation on mount, which for this
dashboard's actual shape (tabbed content that mounts fresh per tab
selection, not one long continuously-scrolling page) produces a
practically equivalent visual moment. See `UI_GUIDE.md` "What Phase 13
Deliberately Did Not Build" for the full technical rationale.

## Investigation Pipeline

`ui/components/investigation_status.py::compute_stage_statuses()` -
Phase 9's pure, already-tested source of truth - is **byte-for-byte
unchanged**. Only the render function changed: stages now draw as a
connected pipeline with per-stage icons and connector lines. An earlier
draft of this phase's work included an `is_active` heuristic (marking
the stage after the last-completed one as "pulsing") that was caught and
removed during this phase's own testing: it produced a **false "still
in progress" pulse** on a stage the pipeline had legitimately and
permanently stopped before reaching (e.g. everything after an ambiguous
identity) - exactly the "fake progress after completion" failure mode
Section 15/34 of this phase's spec explicitly prohibits.
`tests/test_investigation_pipeline_render.py` locks in the corrected
behavior: this panel only ever renders a persisted, terminal result (or
`None`), so it never emits an `active` dot at all - the genuinely
in-progress moment lives only in `run_investigation()`'s own untouched,
real-time `st.status()` stream.

## Evidence UI

Evidence-catalog entries and news cards gained `.aura-evidence-card`
hover elevation and a per-`evidence_type` icon
(`ui/components/evidence_catalog_panel.py::_TYPE_ICON`). No evidence
card's underlying data or evidence-ID logic changed - `evidence_badge_html()`
and the catalog's Python-generated IDs are untouched.

## Financial UI

`ui/components/metrics_dashboard.py`'s tiles now carry `.aura-metric-tile`
(a staggered fade-in reveal) and, for a `not_calculable` metric, an "ⓘ"
icon whose `title` attribute holds the exact calculation-failure reason
already provided by the backend - still displayed as "Not calculable,"
never `0` or blank, confirmed by
`test_not_calculable_metric_renders_as_text_never_zero`.

## News UI

`ui/components/news_card.py` gained `.aura-evidence-card` hover
elevation and a dedicated `.aura-claim-badge` class for the evidence-
status label. The neutral-color mapping (`_EVIDENCE_STATUS_COLOR`) was
already correct from Phase 5 - re-verified, not changed -
`test_allegation_does_not_use_the_danger_color_variable` confirms an
allegation never receives the danger/red token.

## Critic UI

Not modified this phase beyond the shared `.aura-card` hover/transition
base already inherited by every card in the app. `render_critic_card()`
already matched the Phase 13 spec's own example closely (a neutral
status grid, no numeric completeness score, no risk language) - judged
not to need a rewrite, consistent with this phase's "don't redesign what
already works" instruction.

## Verdict UI

See "UI Redesign" above. Explicitly re-verified: no confetti, no
celebration animation, no numeric score, regardless of verdict category
(`test_verdict_card_never_shows_a_numeric_score_or_celebration`).
`render_limitations()` was restyled from a neutral card to an explicit
`.aura-limitation-card` (calm amber accent) - uncertainty as a stated
design feature, not an implied failure.

## Responsive Design

Two breakpoints (`768px`, `480px`) added to `ui/styles/aura.css`,
restacking the hero, shrinking the wordmark/tagline, and column-stacking
the prompt-library toolbar; `div[data-testid="stHorizontalBlock"]` gets
`flex-wrap` at the 768px breakpoint so Streamlit's own column layout
(used throughout the prompt grid and metric tiles) wraps instead of
overflowing. **Manually verified in this session** by inspecting the
generated CSS/HTML structure and reasoning about Streamlit's own
responsive column behavior; **not verified against a real rendered
browser at each literal viewport width** - `AppTest` runs headless and
reports element state, not pixel layout, so an actual visual/pixel
regression at 400px could not be observed directly in this environment.
This is reported honestly as a manual-inspection claim, not a
browser-verified one.

## Accessibility

`:focus-visible` rings added for buttons, text inputs, and select boxes
(`--aura-accent`, 2px, 2px offset) - keyboard navigation is never
invisible. No status is color-only: every colored badge/label already
carries its own text ("Sufficient," "Reported allegation," "Not
calculable"). `prefers-reduced-motion: reduce` is honored globally.
Screen-reader-specific testing (e.g. actual assistive-technology
verification) was **not performed** - out of scope for this session's
available tooling; flagged in "Known Limitations."

## Reduced Motion

One global `@media (prefers-reduced-motion: reduce)` block at the top of
`ui/styles/aura.css` sets `animation-duration`, `transition-duration`,
and `scroll-behavior` to effectively zero for every selector in the
stylesheet - verified by
`test_reduced_motion_disables_animation_and_transition_durations`
parsing the actual rule out of the CSS file. State changes (a card's
final color/opacity, a checkmark appearing) are preserved; only the
motion of getting there is removed, exactly as the spec requires.

## Performance

No new backend call, LLM call, or graph invocation was introduced by any
UI change. `test_premium_ui_refresh_safety.py` proves the complete
Phase 13 surface (prompt search, category filtering, prompt selection,
tab switching, five bare reruns standing in for "the user scrolled" -
Streamlit has no server-side scroll event to test against at all) adds
**zero** additional graph/LLM calls both before and after one real
investigation completes. No new `time.sleep()`, no fabricated progress
percentage, no polling loop was added anywhere.

## Refresh Safety

Re-verified end to end against the exact scenario Section 31 of this
phase's spec describes: open the app → use a prompt → edit in a real
charity name → start exactly one investigation → switch through every
result tab → use the prompt library again (search + filter) → five bare
reruns. Result: exactly one investigation (3 real-shaped LLM calls:
intake, evidence critic, final assessment) at the start, zero more
afterward, and the persisted verdict is never regenerated. A second,
narrower test additionally proves that with NO investigation ever
started, five bare reruns against a graph stub that raises on any call
never trip it - i.e. the prompt library and hero rendering alone cannot
reach the graph under any circumstance.

## Backend Regression

Zero backend files were modified this phase. `app/agents/graph.py`,
`app/services/evidence_critic.py`, `app/services/final_assessment.py`,
`app/services/investigation_planner.py`, `app/services/investigation_actions.py`,
`app/mcp/*`, `app/observability/*`, and every Phase 1-12 API route are
byte-for-byte unchanged (confirmed via `git status`/`git diff` - see
"Files Changed"). The two new backend-adjacent files
(`app/schemas/prompt_library.py`, `app/services/prompt_library.py`) are
pure additions with zero imports from and zero calls into any existing
investigation/evidence/verdict code - `compute_stage_statuses()`
(the one existing pure function this phase's UI work depends on most
heavily) is provably unchanged, since `tests/test_investigation_pipeline_render.py`'s
first three tests re-run Phase 9's own assertions against it verbatim
and all still pass.

## Security Regression

Re-ran the full Phase 12 security sweep after all Phase 13 changes:

- `ruff check app/ ui/ tests/` → **All checks passed!** (one real
  finding along the way - a false-positive `S105` "hardcoded password"
  on the literal string `"{charity}"` - suppressed inline with
  `# noqa: S105 # nosec B105` and a one-line comment explaining why,
  not silently ignored).
- `bandit -r app/ ui/` → **0 issues** across 8450 lines of code (up from
  Phase 12's 7980 - the growth is exactly this phase's new files).
- `pip check` → **No broken requirements found** (no new dependency was
  added this phase at all - the Prompt Library and every visual change
  use only Pydantic, Streamlit, and plain CSS, all already present).
- Grep sweep for `eval(`, `exec(`, `os.system`, `pickle.loads`,
  `subprocess`, `shell=True`, and hardcoded secret patterns across
  `app/` and `ui/` → zero real matches (the only "subprocess" hits are
  the same pre-existing, already-justified Phase 11 docstring mentions
  in `app/mcp/client.py`/`server.py`).
- `git status` confirmed no `.env`, no stray debug file, no accidentally
  committed screenshot, before staging.

## Files Changed

**New:** `app/schemas/prompt_library.py`, `app/services/prompt_library.py`,
`ui/components/prompt_library.py`, `UI_GUIDE.md`, `PHASE_13_REPORT.md`,
`tests/test_prompt_library_schema.py`, `tests/test_prompt_library_service.py`,
`tests/test_prompt_library_security.py`, `tests/test_prompt_library_ui.py`,
`tests/test_ui_css_design_system.py`, `tests/test_investigation_pipeline_render.py`,
`tests/test_premium_ui_components.py`, `tests/test_premium_ui_refresh_safety.py`

**Modified:** `ui/styles/aura.css` (major additive extension - tokens,
hero, pipeline, prompt library, verdict-hero, evidence/metric cards,
reduced-motion, responsive breakpoints; nothing removed), `ui/streamlit_app.py`
(imports + two new calls in `main()`: `apply_pending_prompt()` and
`render_prompt_library()`, both before `render_investigation_form()`;
`run_investigation()` itself untouched), `ui/components/header.py`
(rewritten as a premium hero), `ui/components/investigation_form.py`
(input-card styling + inline empty-submission feedback; return contract
unchanged), `ui/components/investigation_status.py` (pipeline render
upgrade; `compute_stage_statuses()` unchanged), `ui/components/verdict_card.py`
(verdict-hero glow, staggered reason cards, limitation-card restyle),
`ui/components/metrics_dashboard.py` (metric-tile class, not-calculable
tooltip), `ui/components/news_card.py` (evidence-card hover, claim-badge
class), `ui/components/evidence_catalog_panel.py` (hover class, per-type
icons, new `source_verification` group), `README.md` (new "Phase 13"
section, updated scope heading, project structure, testing section).

**Explicitly not modified:** every file under `app/agents/`,
`app/mcp/`, `app/observability/`, and every existing `app/services/*.py`
other than the two brand-new prompt-library files.

## Screenshots / Demo Notes

No screenshots were captured or committed this phase (none were provided
in the repository, and this environment has no browser to render and
capture the live app from - `AppTest` verifies element state and HTML
output, not pixel appearance). `SUBMISSION_CHECKLIST.md`'s screenshot
checklist items remain the team's to complete against a real running
instance (`streamlit run ui/streamlit_app.py`) before submission - not
fabricated here.

## Known Limitations

- **True scroll-linked JS animations were not built** - a deliberate,
  documented architectural decision (see "Scroll Animations" above), not
  a missed requirement.
- **Responsive layout was verified by structural/CSS inspection, not a
  real rendered browser at each viewport width** - no browser is
  available in this environment; the team should do a quick visual pass
  at 400px/768px/1024px/desktop before the live demo.
- **Accessibility was verified for contrast, focus rings, and reduced-
  motion behavior, not with real assistive technology** (no screen
  reader available in this environment).
- **Favorites and recently-used prompts were not implemented** -
  explicitly marked optional in the spec ("if simple," "if safe");
  skipped to keep the prompt library's session-state surface minimal.
- **No demo mode was added** - judged unnecessary given the existing
  dashboard's fully deterministic, already-tested rendering path; adding
  one risked exactly the "synthetic data could be mistaken for real
  evidence" confusion the spec warns against.
- **18 prompts, not an exhaustive catalog** - enough to meaningfully
  cover all 9 required categories with realistic, non-redundant
  templates; adding more is a pure data addition (see `UI_GUIDE.md`
  "Adding a new prompt"), not an architecture change.

## Git Commit

`5f043fa` — "feat: add premium AURA UI and prompt library" (23 files
changed, 2985 insertions, 42 deletions). `git status` was clean of any
`.env`, secret, screenshot, or debug artifact both before staging and
immediately after this commit.
