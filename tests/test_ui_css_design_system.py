"""Phase 13 design-system static tests (categories P/Q accessibility &
motion-quality checks that don't require a browser).

These tests inspect `ui/styles/aura.css` as text - proving the required
tokens/classes/behaviors exist, and proving the specific "no fake
progress forever" rule (section 15/34 of the Phase 13 spec): every
`infinite` animation in the stylesheet is one of the explicitly
justified, reviewed exceptions in `_ALLOWED_INFINITE_ANIMATION_NAMES`
below (the active-pipeline-node pulse, the hero's own slow background
drift, and the capabilities ticker's marquee scroll), never a decorative
animation applied unconditionally to a static element.
"""
import re
from pathlib import Path

CSS_PATH = Path(__file__).resolve().parent.parent / "ui" / "styles" / "aura.css"
CSS = CSS_PATH.read_text(encoding="utf-8")


def test_css_file_exists_and_is_non_trivial():
    assert CSS_PATH.exists()
    assert len(CSS) > 1000


# --- Reduced motion ---

def test_prefers_reduced_motion_media_query_exists():
    assert "prefers-reduced-motion: reduce" in CSS


def test_reduced_motion_disables_animation_and_transition_durations():
    match = re.search(
        r"@media \(prefers-reduced-motion: reduce\)\s*\{([^}]*\{[^}]*\}[^}]*)\}", CSS, re.DOTALL
    )
    assert match, "expected a prefers-reduced-motion block with a nested rule"
    block = match.group(1)
    assert "animation-duration" in block
    assert "transition-duration" in block


# --- Design tokens ---

def test_color_tokens_defined_for_every_semantic_role():
    for token in (
        "--aura-bg", "--aura-text-primary", "--aura-text-secondary", "--aura-accent",
        "--aura-success", "--aura-warning", "--aura-danger", "--aura-info",
    ):
        assert token in CSS


def test_spacing_scale_defined():
    for token in ("--aura-space-1", "--aura-space-3", "--aura-space-6"):
        assert token in CSS


def test_motion_duration_tokens_are_within_the_micro_interaction_range():
    """The project's own rule: transitions ~150-300ms unless a longer
    reveal has a clear one-shot purpose (aura-motion-reveal is allowed
    to be longer since it is a one-time entrance, not a hover repeat)."""
    fast = int(re.search(r"--aura-motion-fast:\s*(\d+)ms", CSS).group(1))
    base = int(re.search(r"--aura-motion-base:\s*(\d+)ms", CSS).group(1))
    assert 100 <= fast <= 300
    assert 150 <= base <= 300


# --- Required component classes exist (hero, pipeline, prompt library,
#     verdict, evidence, metric, responsive) ---

def test_hero_classes_exist():
    for cls in (".aura-hero", ".aura-hero-mark", ".aura-hero-tagline", ".aura-hero-sub"):
        assert cls in CSS


def test_pipeline_classes_exist():
    for cls in (
        ".aura-pipeline", ".aura-pipeline-node", ".aura-pipeline-dot",
        ".aura-pipeline-connector", ".aura-pipeline-dot.active", ".aura-pipeline-dot.complete",
    ):
        assert cls in CSS


def test_prompt_library_classes_exist():
    for cls in (".aura-prompt-card", ".aura-chip", ".aura-chip.active", ".aura-prompt-tag"):
        assert cls in CSS


def test_verdict_hero_classes_exist():
    for cls in (".aura-verdict-hero", ".glow-favorable", ".glow-significant_concerns"):
        assert cls in CSS


def test_evidence_and_metric_classes_exist():
    for cls in (".aura-evidence-card", ".aura-metric-tile", ".aura-limitation-card"):
        assert cls in CSS


def test_stagger_utility_classes_exist_and_are_capped_at_six():
    for i in range(1, 7):
        assert f".aura-stagger-{i}" in CSS
    assert ".aura-stagger-7" not in CSS


def test_focus_visible_styles_exist_for_keyboard_navigation():
    assert "focus-visible" in CSS


# --- Responsive breakpoints ---

def test_responsive_breakpoints_exist():
    assert "@media (max-width: 768px)" in CSS
    assert "@media (max-width: 480px)" in CSS


def test_no_fixed_pixel_widths_wider_than_a_mobile_viewport_in_new_rules():
    """A crude but useful guard: no new Phase 13 class sets a hardcoded
    `width` wider than 480px, which would force horizontal overflow on
    a narrow viewport."""
    phase_13_section = CSS.split("PHASE 13")[-1]
    for match in re.finditer(r"(?<!min-)(?<!max-)width:\s*(\d+)px", phase_13_section):
        assert int(match.group(1)) <= 480, f"found a wide fixed width: {match.group(0)}"


# --- Animation discipline: every `infinite` animation is a justified,
#     state-gated exception, never unconditional decoration ---

_ALLOWED_INFINITE_ANIMATION_NAMES = {"aura-pulse", "aura-hero-drift", "aura-marquee-scroll"}


def test_every_infinite_animation_is_an_explicitly_allowed_one():
    infinite_rules = re.findall(r"animation:\s*([a-zA-Z0-9_-]+)[^;]*\binfinite\b", CSS)
    assert infinite_rules, "expected at least the pulse/hero-drift infinite animations to exist"
    for name in infinite_rules:
        assert name in _ALLOWED_INFINITE_ANIMATION_NAMES, (
            f"animation '{name}' loops forever but is not in the reviewed allowlist - "
            "an infinite animation must correspond to a genuinely ongoing, real state "
            "(e.g. the active pipeline node), never decoration on a static element"
        )


def test_pulse_animation_is_only_applied_to_the_active_pipeline_state():
    """The active-node pulse (.aura-pipeline-dot.active) is the one
    legitimate "work is happening" animation - confirm it isn't also
    slapped onto something that renders unconditionally."""
    active_rule = re.search(r"\.aura-pipeline-dot\.active\s*\{([^}]*)\}", CSS, re.DOTALL)
    assert active_rule
    assert "aura-pulse" in active_rule.group(1)
    complete_rule = re.search(r"\.aura-pipeline-dot\.complete\s*\{([^}]*)\}", CSS, re.DOTALL)
    assert complete_rule
    assert "infinite" not in complete_rule.group(1)


def test_verdict_reveal_animation_is_one_shot_not_looping():
    verdict_rule = re.search(r"\.aura-verdict-hero\s*\{([^}]*)\}", CSS, re.DOTALL)
    assert verdict_rule
    assert "infinite" not in verdict_rule.group(1)


# --- No celebration / confetti anywhere ---

def test_no_confetti_or_celebration_styling_exists():
    forbidden = ["confetti", "celebrat", "firework", "balloon"]
    lowered = CSS.lower()
    for term in forbidden:
        assert term not in lowered
