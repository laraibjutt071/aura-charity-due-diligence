"""Rendering for Phase 2 charity identification outcomes.

Every value rendered here comes directly from the LangGraph state produced
by a real ProPublica lookup + deterministic identity resolution - nothing
is fabricated or guessed for display purposes.
"""
from typing import Optional

import streamlit as st

from ui.components.evidence_badge import evidence_badge_html
from ui.components.icons import icon_svg

CONFIDENCE_COLOR = {"HIGH": "var(--aura-success)", "MEDIUM": "var(--aura-warning)", "LOW": "var(--aura-danger)"}


def _field_row(label: str, value: Optional[str]) -> str:
    display = value if value else "Not available"
    return (
        f'<div style="margin-bottom:10px;">'
        f'<div style="color:var(--aura-text-muted);font-size:0.78rem;'
        f'text-transform:uppercase;letter-spacing:0.04em;">{label}</div>'
        f'<div style="color:var(--aura-text-primary);font-size:1rem;">{display}</div>'
        f"</div>"
    )


def render_verified_card(
    organization: dict, reasons: list[str], confidence: str, evidence_id: Optional[str] = None
) -> None:
    location = ", ".join(part for part in [organization.get("city"), organization.get("state")] if part)
    color = CONFIDENCE_COLOR.get(confidence, "var(--aura-text-secondary)")
    badge_html = evidence_badge_html(evidence_id)

    reasons_html = "".join(f"<li>{r}</li>" for r in reasons) or "<li>Matched in the nonprofit registry</li>"

    exemption_status = organization.get("exemption_status") or {}
    deductibility_display = exemption_status.get("deductibility_status")
    is_private_foundation = exemption_status.get("is_private_foundation")
    foundation_type_display = (
        "Private foundation" if is_private_foundation is True
        else "Public charity" if is_private_foundation is False
        else None
    )

    st.markdown(
        f"""
        <div class="aura-card">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;">
                <div style="display:flex;align-items:center;gap:6px;color:var(--aura-success);font-size:0.78rem;font-weight:700;
                            letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                    {icon_svg("check", size=14, stroke_width=2.4)} Verified Organization
                </div>
                {badge_html}
            </div>
            <div style="font-size:1.4rem;font-weight:700;margin-bottom:14px;">{organization.get("name", "Unknown")}</div>
            {_field_row("EIN", organization.get("ein"))}
            {_field_row("Location", location or None)}
            {_field_row("Classification", organization.get("classification"))}
            {_field_row("Tax-Deductible Contributions", deductibility_display)}
            {_field_row("Foundation Type", foundation_type_display)}
            <div style="margin-bottom:10px;">
                <div style="color:var(--aura-text-muted);font-size:0.78rem;
                            text-transform:uppercase;letter-spacing:0.04em;">Identity Confidence</div>
                <div style="color:{color};font-weight:700;font-size:1rem;">{confidence}</div>
            </div>
            <div style="margin-top:14px;">
                <div style="color:var(--aura-text-muted);font-size:0.78rem;
                            text-transform:uppercase;letter-spacing:0.04em;margin-bottom:4px;">
                    Why this match?
                </div>
                <ul style="margin:0;padding-left:20px;color:var(--aura-text-secondary);font-size:0.9rem;">
                    {reasons_html}
                </ul>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    _render_source(organization.get("source"), organization.get("profile_url"))


def _render_source(source: Optional[str], profile_url: Optional[str]) -> None:
    link = f' — <a href="{profile_url}" target="_blank" style="color:var(--aura-accent);">view profile</a>' if profile_url else ""
    st.markdown(
        f'<div class="aura-chat-hint">Source: {source or "ProPublica Nonprofit Explorer"}{link}</div>',
        unsafe_allow_html=True,
    )


def render_ambiguous_candidates(candidates: list[dict]) -> Optional[dict]:
    st.markdown(
        f"""
        <div class="aura-card">
            <div style="display:flex;align-items:center;gap:6px;color:var(--aura-warning);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                {icon_svg("exclamation-triangle", size=14, stroke_width=2.2)} Multiple Possible Matches
            </div>
            <div>Several organizations may match your request. Please select one.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not candidates:
        return None

    options = []
    for c in candidates:
        org = c["organization"]
        location = ", ".join(part for part in [org.get("city"), org.get("state")] if part)
        label = f'{org.get("name")} — EIN {org.get("ein")}' + (f" ({location})" if location else "")
        options.append(label)

    choice = st.radio("Select the correct organization:", options, key="aura_candidate_choice")
    selected = candidates[options.index(choice)] if choice else None

    if selected and st.button("Confirm selection"):
        st.session_state["aura_selected_candidate"] = selected
        st.success(
            f'Selected: {selected["organization"]["name"]}. '
            "This selection will carry forward once later phases are implemented."
        )
        _render_source("ProPublica Nonprofit Explorer", selected["organization"].get("profile_url"))

    return selected


def render_not_found() -> None:
    st.markdown(
        f"""
        <div class="aura-card aura-empty-state">
            <div class="aura-empty-icon">{icon_svg("no-symbol", size=34, stroke_width=1.5)}</div>
            <div class="aura-empty-title">No matching organization was found in the searched registry.</div>
            <div>Try refining the charity name, adding a state, or providing its EIN if you know it.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
