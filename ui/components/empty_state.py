"""Empty investigation state - shown before any query has been submitted.

Phase 1 must not display fake charity results or fabricated metrics, so
this component only ever renders a neutral placeholder.
"""
import streamlit as st

from ui.components.icons import icon_svg


def render_empty_state() -> None:
    st.markdown(
        f"""
        <div class="aura-card aura-empty-state">
            <div class="aura-empty-icon">{icon_svg("magnifying-glass", size=34, stroke_width=1.5)}</div>
            <div class="aura-empty-title">No investigation yet</div>
            <div>Ask about a charity below to start a due-diligence investigation.</div>
            <div class="aura-chat-hint" style="margin-top:8px;">Currently covers US 501(c)(3)
            organizations using real IRS/ProPublica records - broader country coverage may
            come later, and AURA will never make a claim about a charity it has no real
            evidence source for.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
