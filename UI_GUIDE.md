# AURA UI Guide (Phase 13)

This is the design reference for AURA's Streamlit dashboard: the design
principles, the component system, the motion rules, the Prompt Library's
structure, accessibility behavior, and concrete do/don't examples. It
documents `ui/styles/aura.css` and `ui/components/*` as they actually
are - not an aspirational spec.

## Design Principles

**"Evidence first. AI second."** Every visual decision serves that
sentence. AURA should read as a **premium, calm, trustworthy research
product** - closer to an enterprise intelligence dashboard than a
consumer app or a hackathon demo. Concretely:

1. **Calm over flashy.** No rainbow gradients, no glowing borders that
   never turn off, no particle effects, no bouncing buttons. Motion
   exists to communicate a state change, never as ambient decoration.
2. **Neutral over alarmist.** An allegation gets a muted amber label,
   never red. A limitation gets a calm "Evidence Limitations" card, not
   an error banner. Uncertainty is a feature of the product, not a
   failure of it.
3. **Honest over polished.** A missing financial figure says "Not
   calculable," never `0` or a blank. A stage the pipeline never reached
   stays "Pending," never a fake checkmark. If the backend doesn't know
   something, the UI doesn't pretend to.
4. **No manufactured certainty.** No numeric charity score exists
   anywhere in this UI - not because it was removed, but because no
   backend field could ever hold one (see `PHASE_8_REPORT.md`). No
   confetti or celebration animation ever fires for a "favorable"
   verdict - this is due diligence, not a reward.

## Component System

### Design tokens (`ui/styles/aura.css`)

| Token group | Examples | Purpose |
|---|---|---|
| Color | `--aura-bg`, `--aura-accent`, `--aura-success/warning/danger/info` | One semantic palette, dark-first |
| Radius | `--aura-radius-sm/md/lg/xl` | 8px → 28px, consistent rounding |
| Shadow | `--aura-shadow`, `--aura-shadow-lift` | Resting vs. hover elevation |
| Spacing | `--aura-space-1` … `--aura-space-6` | 4px → 32px scale |
| Motion | `--aura-motion-fast/base/slow/reveal`, `--aura-ease` | 150ms → 600ms, one shared easing curve |

Every new Phase 13 class is prefixed `aura-` and additive - nothing from
Phase 1-9's original stylesheet was removed or renamed.

### Card styles

- `.aura-card` — the base glass panel every section uses (unchanged since Phase 1).
- `.aura-card-hoverable` — opt-in hover elevation (translateY + shadow) for cards that represent something worth inspecting (news, evidence catalog, prompt library). Static informational cards (filing metadata, critic stats) do NOT get this - not everything should look clickable.
- `.aura-evidence-card` — hover elevation specifically for evidence-bearing cards (news, catalog entries).
- `.aura-limitation-card` — a calm, amber-left-bordered card for uncertainty/limitations - deliberately NOT the danger-red styling used for actual errors.
- `.aura-verdict-hero` — the single largest visual moment; a one-shot fade+scale-in with a verdict-colored glow (`.glow-favorable`, `.glow-caution`, `.glow-significant_concerns`, `.glow-insufficient_evidence`).
- `.aura-metric-tile` — financial metric tiles; a subtle fade-in reveal, staggered via `.aura-stagger-N`.

### Buttons, inputs, badges

- Primary buttons (`div.stButton > button`) get hover lift, an active-press state, a disabled state, and a `:focus-visible` ring.
- Text inputs get a focus border-glow using `--aura-accent`.
- `.aura-badge` / `.aura-evidence-badge` / `.aura-claim-badge` — small pill labels; colors are always semantic (success/warning/danger/info/accent), never decorative.
- `.aura-chip` / `.aura-chip.active` — category filter chips (prompt library).

### The investigation pipeline (`ui/components/investigation_status.py`)

A connected, icon-per-stage pipeline (`.aura-pipeline`, `.aura-pipeline-node`, `.aura-pipeline-dot`, `.aura-pipeline-connector`) with four states: `pending` (neutral), `active` (pulsing - reserved for genuinely in-progress work), `complete` (a one-shot checkmark-reveal), `needs`/`unavailable` (amber/red, matching the existing Phase 9 semantics). `compute_stage_statuses()` - the pure function computing which state each stage is in - is completely unchanged from Phase 9; Phase 13 only changed how its output is drawn.

**Critical invariant**: this panel only ever renders a *persisted, already-terminal* result (or `None` before any investigation). It therefore never draws an `active` (pulsing) node - that would visually claim work is ongoing after it has already stopped. The one place a stage genuinely IS in progress - `run_investigation()`'s live `st.status()` stream in `ui/streamlit_app.py` - has its own separate, real-time text feed and was intentionally left untouched this phase (it is exactly the code path Phase 9's refresh-safety tests protect).

## Animation Principles

Every animation in `ui/styles/aura.css` must answer: **why does this help the user?**

| Animation | Trigger | Duration | Loops? |
|---|---|---|---|
| `aura-fade-in` | Any card mounting | 400-600ms | No |
| `aura-pulse` | `.aura-pipeline-dot.active` only | 1.6s | **Yes** - reserved for genuine in-progress state |
| `aura-hero-drift` | Hero background | 18s | **Yes** - a barely-perceptible ambient wash, not a distraction |
| `aura-check-reveal` | A pipeline stage completing | 320ms | No |
| `aura-verdict-reveal` | Verdict card mounting | 600ms | No |
| `aura-underline-grow` | Hero tagline underline | 600ms, 0.15s delay | No |
| Stagger (`.aura-stagger-1..6`) | Sequential reason/evidence cards | 50ms increments, capped at 6 | No |

`tests/test_ui_css_design_system.py::test_every_infinite_animation_is_an_explicitly_allowed_one`
enforces this table mechanically: any new `infinite` CSS animation that
isn't `aura-pulse` or `aura-hero-drift` fails CI - a guardrail against
future "just add a spinner" scope creep.

**`prefers-reduced-motion: reduce`** zeroes every `animation-duration` and
`transition-duration` site-wide (one global media query at the top of
`aura.css`) - state changes (a card appearing, a color changing) still
happen instantly; only the *motion* of getting there is removed.

### Do / Don't

| Do | Don't |
|---|---|
| Reveal a verdict once, with a glow matching its category | Add confetti or a bounce for a favorable verdict |
| Pulse the one pipeline node that's genuinely active right now | Pulse a node after the investigation has already finished |
| Stagger 3-6 reason cards by 50ms each | Animate every element on the page independently on every rerun |
| Show "Not calculable" with a tooltip explaining why | Show `0%` or leave the tile blank |
| Give an allegation a neutral amber badge | Give an allegation red/danger styling |
| Let the user edit a `[charity name]` placeholder | Silently invent a real charity name into a template |

## Prompt Library Structure

Data lives in two layers, mirroring this project's existing schema/service split:

- **`app/schemas/prompt_library.py`** — `PromptTemplate` (Pydantic model: `id`, `title`, `category`, `description`, `template`, `tags`, `icon`) and the closed `PromptCategory` literal (9 categories). `template` is bounded to 500 characters - the exact same limit as `IdentifyRequest.query` - because a template IS query text, never a privileged second input.
- **`app/services/prompt_library.py`** — the static `PROMPT_LIBRARY: list[PromptTemplate]` (18 prompts as of this phase) plus three pure functions: `list_categories()`, `search_prompts(query, category)`, `get_prompt_by_id(id)`. Zero I/O, zero Streamlit dependency - fully unit-testable.
- **`ui/components/prompt_library.py`** — the Streamlit rendering layer: a search box, a category `st.selectbox`, a responsive card grid, and a `st.code()` block per prompt (which gives a free, native copy-to-clipboard icon - no custom JS needed).

### The security boundary

A prompt template is **UX convenience text, never a privileged input**.
Selecting "Use this prompt" only ever writes to
`st.session_state["aura_pending_prompt"]`, which `apply_pending_prompt()`
applies to the exact same `aura_query_input` field a manually-typed
charity name already uses - before that widget is instantiated for the
rerun (Streamlit's own rule for pre-populating a widget from elsewhere).
From that point on, prompt-library-sourced text and hand-typed text are
byte-for-byte indistinguishable to every downstream system: Claude's
intake agent, the Evidence Critic, the retry planner, the MCP gateway's
closed tool allowlist, and the final-assessment safety gates all apply
identically. A template **cannot**:

- select an MCP tool (neither prompt-library module imports `app.mcp` at all - `tests/test_prompt_library_security.py` proves this via AST inspection, not just a promise)
- alter a system prompt (system prompts are static module constants, never built from request text)
- force a verdict (the same deterministic Phase 8 safety gates apply)
- execute code or fetch a URL (no template contains one; the schema forbids multi-line text)

### Adding a new prompt

Append one `PromptTemplate(...)` entry to `PROMPT_LIBRARY` in
`app/services/prompt_library.py`, using `{charity}` wherever the donor's
charity name belongs. The module-level duplicate-ID check and the
Pydantic schema validate it automatically at import time - an invalid
entry fails immediately, not silently.

## Accessibility

- Every button, text input, and select box has a visible `:focus-visible` outline (`--aura-accent`, 2px, 2px offset) - keyboard-only navigation is never invisible.
- Color is never the only signal: every status also has a text label ("Not calculable," "Reported allegation," "Sufficient") alongside its color.
- `prefers-reduced-motion: reduce` is honored globally (see "Animation Principles").
- No information is conveyed by animation alone - every animated reveal shows the same content a static render would; the animation is a bonus, not a requirement to understand the page.

## Responsive Behavior

Two breakpoints (`768px`, `480px`) restack the hero, shrink the wordmark, wrap the prompt-library toolbar into a column, and let Streamlit's own horizontal-block flex-wrap engage for narrower cards. No table, card, or button in this UI produces horizontal page overflow at a 400px viewport (verified manually - AppTest runs headless and cannot measure real layout, so this is a manual-inspection claim, stated honestly as such in `PHASE_13_REPORT.md`).

## What Phase 13 Deliberately Did Not Build

- **True scroll-linked (`IntersectionObserver`) reveal animations.** Streamlit's `st.markdown(unsafe_allow_html=True)` never executes injected `<script>` tags (a browser-level behavior, not a Streamlit limitation - script tags inserted via `innerHTML`-equivalent APIs are inert by design), and `st.components.v1.html` runs in a sandboxed iframe that cannot observe the parent document's scroll position without a fragile, versioned cross-frame hack. Instead, Phase 13 uses one-shot CSS entrance animations on render/mount, which for this dashboard's actual shape (tabbed content that mounts fresh per tab selection) produces a visually equivalent "reveal" moment without the fragility.
- **JS-driven number count-up animations.** Same iframe/script-execution constraint. Financial metric tiles instead get a CSS fade+scale-in reveal - still "only animate after the real result exists," per the spec, just not a literal counting animation.
- **Favorites / recently-used prompts.** Marked optional ("if simple," "if safe") in the spec; skipped to keep the library's session-state surface minimal and avoid enlarging the refresh-safety test matrix for a non-essential convenience.
- **Demo mode.** The existing dashboard already has a strong, fully deterministic test path (every UI test in this project fakes external services, never fabricates evidence) - a separate synthetic "demo mode" was judged unnecessary and risked exactly the "fake evidence" confusion the Phase 13 spec explicitly warns against.
