"""Final due-diligence verdict display - Phase 8.

This is the final, explainable output of an AURA investigation - never a
"safe to donate"/"do not donate" instruction, never a numeric risk/trust
score. Every reason, concern, and positive indicator shown here traces
back to a specific, Python-generated evidence reference the underlying
FinalVerdict was validated against before being trusted at all.
"""
import streamlit as st

VERDICT_LABEL = {
    "favorable": "Favorable",
    "caution": "Caution",
    "significant_concerns": "Significant Concerns",
    "insufficient_evidence": "Insufficient Evidence",
}

VERDICT_DESCRIPTION = {
    "favorable": "Available evidence does not reveal significant concerns within the scope AURA investigated.",
    "caution": "Evidence contains limitations, moderate concerns, or unresolved issues worth considering.",
    "significant_concerns": "Evidence contains substantial, source-supported concerns that materially affect this assessment.",
    "insufficient_evidence": "Available evidence is not sufficient to responsibly reach a stronger conclusion.",
}

_VERDICT_COLOR = {
    "favorable": "var(--aura-success)",
    "caution": "var(--aura-warning)",
    "significant_concerns": "var(--aura-danger)",
    "insufficient_evidence": "var(--aura-text-muted)",
}


def render_verdict_card(verdict: dict) -> None:
    """The single strongest visual moment in the UI (Phase 13 design
    goal) - a one-shot fade/scale-in reveal with a verdict-colored glow,
    never a celebratory animation (no confetti, no bounce) regardless of
    verdict category: this is a due-diligence analysis, not a reward."""
    v = verdict.get("verdict")
    color = _VERDICT_COLOR.get(v, "var(--aura-text-secondary)")
    glow_class = f"glow-{v}" if v in VERDICT_LABEL else ""
    st.markdown(
        f"""
        <div class="aura-card aura-verdict-hero {glow_class}">
            <div style="color:var(--aura-text-muted);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                AURA Final Assessment
            </div>
            <div style="font-size:1.6rem;font-weight:700;color:{color};margin-bottom:6px;">
                {VERDICT_LABEL.get(v, v)}
            </div>
            <div style="color:var(--aura-text-secondary);font-size:0.85rem;margin-bottom:10px;">
                {VERDICT_DESCRIPTION.get(v, "")}
            </div>
            <div style="color:var(--aura-text-muted);font-size:0.8rem;">
                Confidence in this assessment:
                <strong style="text-transform:capitalize;">{verdict.get("confidence", "unknown")}</strong>
            </div>
            <div style="color:var(--aura-text-secondary);font-size:0.92rem;margin-top:12px;">
                {verdict.get("summary", "")}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="aura-chat-hint">Based on the evidence AURA reviewed, within the scope it '
        "investigated - not a guarantee, not financial or legal advice, and not a donation "
        "recommendation.</div>",
        unsafe_allow_html=True,
    )


def _render_reason_group(title: str, items: list[dict], catalog_by_id: dict, accent: str) -> None:
    if not items:
        return
    st.markdown(f"**{title}**")
    for index, item in enumerate(items):
        refs = item.get("evidence_refs", [])
        ref_html = ""
        if refs:
            chips = "".join(
                f'<span class="aura-chat-hint" style="margin-right:10px;">{r}: '
                f'{catalog_by_id.get(r, {}).get("title", r)}</span>'
                for r in refs
            )
            ref_html = f'<div style="margin-top:6px;">{chips}</div>'
        stagger_class = f"aura-stagger-{min(index + 1, 6)}"
        st.markdown(
            f"""
            <div class="aura-card {stagger_class}" style="padding:14px;margin-top:8px;border-color:{accent};">
                <div style="color:var(--aura-text-primary);font-size:0.92rem;">{item.get("text", "")}</div>
                {ref_html}
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_key_reasons(verdict: dict, catalog_by_id: dict) -> None:
    _render_reason_group("Key Reasons", verdict.get("key_reasons", []), catalog_by_id, "rgba(148,163,184,0.35)")


def render_positive_indicators(verdict: dict, catalog_by_id: dict) -> None:
    _render_reason_group(
        "Positive Indicators", verdict.get("positive_indicators", []), catalog_by_id, "rgba(74,222,128,0.35)"
    )


def render_concerns(verdict: dict, catalog_by_id: dict) -> None:
    _render_reason_group("Concerns", verdict.get("concerns", []), catalog_by_id, "rgba(251,191,36,0.35)")


def render_limitations(verdict: dict) -> None:
    """Uncertainty as a design feature, not an error state (Phase 13
    design goal) - a calm amber accent, never the danger-red styling
    used for actual failures elsewhere in this file."""
    limitations = verdict.get("limitations", [])
    if not limitations:
        return
    items = "".join(f"<li>{limitation}</li>" for limitation in limitations)
    st.markdown(
        f"""
        <div class="aura-card aura-limitation-card">
            <div style="color:var(--aura-warning);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                ◐ Evidence Limitations
            </div>
            <ul style="margin:0;padding-left:20px;color:var(--aura-text-secondary);font-size:0.9rem;">{items}</ul>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_unresolved_questions(verdict: dict) -> None:
    questions = verdict.get("unresolved_questions", [])
    if not questions:
        return
    items = "".join(f"<li>{q}</li>" for q in questions)
    st.markdown(
        f"""
        <div class="aura-card">
            <div style="color:var(--aura-text-muted);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                Unresolved Questions
            </div>
            <ul style="margin:0;padding-left:20px;color:var(--aura-text-secondary);font-size:0.9rem;">{items}</ul>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_evidence_sources(verdict: dict) -> None:
    sources = verdict.get("investigated_sources", [])
    if not sources:
        return
    items = "".join(f"<li>{s}</li>" for s in sources)
    st.markdown(
        f"""
        <div class="aura-card aura-empty-state" style="text-align:left;">
            <div style="color:var(--aura-text-muted);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                Investigated Sources
            </div>
            <ul style="margin:0;padding-left:20px;color:var(--aura-text-secondary);font-size:0.9rem;">{items}</ul>
            <div class="aura-chat-hint" style="margin-top:8px;">{verdict.get("evidence_coverage", "")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


_ROLE_LABEL = {
    "key_reasons": "Key Reason",
    "positive_indicators": "Positive Indicator",
    "concerns": "Concern",
}


def render_verdict_explanation(verdict: dict, catalog_by_id: dict) -> None:
    """Render an explicit Evidence -> Finding -> Assessment chain.

    Reuses the exact same validated `key_reasons`/`positive_indicators`/
    `concerns` text and `evidence_refs` the verdict card already shows -
    this is a different, more explicit framing of the same data, never a
    second layer of reasoning invented in the UI.
    """
    rows = []
    for field, role in _ROLE_LABEL.items():
        for item in verdict.get(field, []):
            rows.append((role, item.get("text", ""), item.get("evidence_refs", [])))

    if not rows:
        st.markdown(
            '<div class="aura-chat-hint">No individually evidence-linked reasons were recorded for '
            "this assessment.</div>",
            unsafe_allow_html=True,
        )
        return

    st.markdown("**Why AURA Reached This Assessment**")
    for role, text, refs in rows:
        evidence_chip = ""
        if refs:
            chips = "".join(
                f'<span class="aura-evidence-badge" style="margin-right:6px;">{r}</span>' for r in refs
            )
            titles = ", ".join(catalog_by_id.get(r, {}).get("title", r) for r in refs)
            evidence_chip = f'<div style="margin-bottom:6px;">{chips}<span class="aura-chat-hint">{titles}</span></div>'
        else:
            evidence_chip = '<div class="aura-chat-hint" style="margin-bottom:6px;">No specific evidence reference cited.</div>'

        st.markdown(
            f"""
            <div class="aura-card" style="padding:14px;margin-top:8px;">
                {evidence_chip}
                <div style="color:var(--aura-text-muted);font-size:0.75rem;">↓</div>
                <div style="color:var(--aura-text-primary);font-size:0.92rem;margin:4px 0;">{text}</div>
                <div style="color:var(--aura-text-muted);font-size:0.75rem;">↓</div>
                <span class="aura-badge" style="background:rgba(124,157,255,0.15);color:var(--aura-accent);">
                    {role} considered in the assessment
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_final_assessment_unavailable(errors: list[str]) -> None:
    detail = errors[-1] if errors else "The final assessment could not be completed."
    st.markdown(
        f"""
        <div class="aura-card" style="border-color: rgba(248, 113, 113, 0.35);">
            <div style="color:var(--aura-danger);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                Final Assessment Unavailable
            </div>
            <div>AURA could not complete the final assessment. All evidence collected above remains available.</div>
            <div class="aura-chat-hint" style="margin-top:8px;">{detail}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
