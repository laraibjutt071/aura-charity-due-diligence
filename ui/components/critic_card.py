"""Evidence Critic assessment display - Phase 6.

This is an EVIDENCE REVIEW screen, not a verdict screen. There is
deliberately no "Safe to Donate," "Risk: HIGH," or overall score anywhere
in this file - the underlying CriticAssessment schema has no field that
could express one. Every value shown comes directly from Claude's
structured, schema-validated, hallucination-checked assessment.
"""
import streamlit as st

from ui.components.icons import icon_svg

EVIDENCE_STATUS_LABEL = {
    "sufficient": "Sufficient",
    "needs_more_evidence": "Needs More Evidence",
    "conflicting_evidence": "Conflicting Evidence",
    "insufficient_evidence": "Insufficient Evidence",
}

# Neutral status colors - not a red/green risk scale. "sufficient" gets a
# calm accent; everything else gets a neutral amber signaling "more work
# would help," never "danger."
_STATUS_COLOR = {
    "sufficient": "var(--aura-success)",
    "needs_more_evidence": "var(--aura-warning)",
    "conflicting_evidence": "var(--aura-warning)",
    "insufficient_evidence": "var(--aura-warning)",
}


def _stat_row(label: str, value: str) -> str:
    return f"""
        <div style="padding:12px;">
            <div style="color:var(--aura-text-muted);font-size:0.72rem;
                        text-transform:uppercase;letter-spacing:0.04em;margin-bottom:4px;">
                {label}
            </div>
            <div style="color:var(--aura-text-primary);font-size:1rem;font-weight:600;text-transform:capitalize;">
                {value.replace("_", " ")}
            </div>
        </div>
    """


def render_critic_card(assessment: dict) -> None:
    status = assessment["evidence_status"]
    status_label = EVIDENCE_STATUS_LABEL.get(status, status)
    status_color = _STATUS_COLOR.get(status, "var(--aura-text-secondary)")

    stats_html = "".join(
        _stat_row(label, str(assessment.get(key, "unknown")))
        for key, label in [
            ("confidence", "Confidence"),
            ("evidence_completeness", "Evidence Coverage"),
            ("source_quality", "Source Quality"),
            ("freshness_assessment", "Freshness"),
            ("identity_consistency", "Identity Consistency"),
        ]
    )

    st.markdown(
        f"""
        <div class="aura-card">
            <div style="display:flex;align-items:center;gap:6px;color:var(--aura-text-muted);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                {icon_svg("sparkles", size=14, stroke_width=2)} Evidence Assessment
            </div>
            <div style="font-size:1.4rem;font-weight:700;color:{status_color};margin-bottom:14px;">
                {status_label}
            </div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
                        gap:4px;margin-bottom:10px;background:rgba(255,255,255,0.02);border-radius:12px;">
                {stats_html}
            </div>
            <div style="color:var(--aura-text-secondary);font-size:0.9rem;">
                {assessment.get("reasoning_summary", "")}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_key_findings(assessment: dict) -> None:
    findings = assessment.get("key_findings", [])
    if not findings:
        return

    st.markdown("**Key Findings**")
    for finding in findings:
        ref_html = (
            f'<div class="aura-chat-hint" style="margin-top:4px;">Source: {finding["evidence_ref"]}</div>'
            if finding.get("evidence_ref")
            else ""
        )
        st.markdown(
            f"""
            <div class="aura-card" style="padding:14px;margin-top:8px;">
                <div style="color:var(--aura-text-primary);font-size:0.92rem;">{finding["summary"]}</div>
                {ref_html}
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_conflicting_evidence(assessment: dict) -> None:
    conflicts = assessment.get("conflicting_evidence", [])
    if not conflicts:
        return

    items = "".join(f"<li>{c}</li>" for c in conflicts)
    st.markdown(
        f"""
        <div class="aura-card" style="border-color: rgba(251, 191, 36, 0.35);">
            <div style="display:flex;align-items:center;gap:6px;color:var(--aura-warning);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                {icon_svg("exclamation-triangle", size=14, stroke_width=2.2)} Conflicting Evidence
            </div>
            <ul style="margin:0;padding-left:20px;color:var(--aura-text-secondary);font-size:0.9rem;">{items}</ul>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_evidence_gaps(assessment: dict) -> None:
    gaps = assessment.get("evidence_gaps", [])
    if not gaps:
        return

    items = "".join(f"<li>{g}</li>" for g in gaps)
    st.markdown(
        f"""
        <div class="aura-card">
            <div style="color:var(--aura-text-muted);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                Evidence Gaps
            </div>
            <ul style="margin:0;padding-left:20px;color:var(--aura-text-secondary);font-size:0.9rem;">{items}</ul>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_next_investigation(assessment: dict) -> None:
    suggestions = assessment.get("recommended_next_investigation", [])
    if not suggestions:
        return

    items = "".join(f"<li>{s}</li>" for s in suggestions)
    st.markdown(
        f"""
        <div class="aura-card aura-empty-state" style="text-align:left;">
            <div style="color:var(--aura-text-muted);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                Next Investigation (Suggested Only)
            </div>
            <ul style="margin:0;padding-left:20px;color:var(--aura-text-secondary);font-size:0.9rem;">{items}</ul>
            <div class="aura-chat-hint" style="margin-top:8px;">
                AURA does not act on these suggestions automatically.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_critic_unavailable(errors: list[str]) -> None:
    detail = errors[-1] if errors else "The evidence assessment could not be completed."
    st.markdown(
        f"""
        <div class="aura-card" style="border-color: rgba(248, 113, 113, 0.35);">
            <div style="color:var(--aura-danger);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                Evidence Assessment Unavailable
            </div>
            <div>AURA could not complete the evidence review. The financial and news
            evidence collected above remains available.</div>
            <div class="aura-chat-hint" style="margin-top:8px;">{detail}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
