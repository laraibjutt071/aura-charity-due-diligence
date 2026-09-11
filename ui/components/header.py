"""AURA branding header component."""
import streamlit as st


def render_header(env: str = "development") -> None:
    st.markdown(
        f"""
        <div class="aura-header">
            <div class="aura-logo">AURA</div>
            <div class="aura-tagline">Charity Due Diligence Agent</div>
            <span class="aura-badge env-{env}">{env}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
