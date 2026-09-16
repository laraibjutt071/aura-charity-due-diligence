"""AURA branding hero - Phase 1 header, upgraded to a premium hero in
Phase 13.

Purely presentational: no new state, no backend call, no change to what
`main()` passes in. The tagline/sub-line wording matches
README.md/DEMO_SCRIPT.md's own branding ("Investigate before you
donate." / "Real evidence, transparent reasoning, honest uncertainty.")
so the product's identity is consistent everywhere it appears.
"""
import streamlit as st

from ui.components.icons import icon_svg


def render_header(env: str = "development") -> None:
    # A fixed, page-wide ambient background (slow drift + faint grid) -
    # a plain descendant div rather than styling Streamlit's own `.stApp`
    # root directly; see the `.aura-ambient-bg` comment in aura.css for
    # why that distinction matters here.
    st.markdown('<div class="aura-ambient-bg"></div>', unsafe_allow_html=True)
    # A slim, sticky progress bar that fills as the page scrolls - pure
    # CSS (see .aura-scroll-progress in ui/styles/aura.css), rendered
    # once here at the very top of the scroll container so `position:
    # sticky` has the right place to pin to.
    st.markdown('<div class="aura-scroll-progress"></div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="aura-hero">
            <div class="aura-hero-mark-row">
                <span class="aura-hero-icon">{icon_svg("shield-check", size=40, stroke_width=1.4)}</span>
                <div class="aura-hero-mark">AURA</div>
            </div>
            <div class="aura-hero-title">Charity Due Diligence Intelligence</div>
            <div class="aura-hero-tagline">Investigate before you donate.</div>
            <div class="aura-hero-sub">
                Real evidence, transparent reasoning, honest uncertainty - AURA never
                guesses a missing figure, never treats an allegation as fact, and never
                reduces a charity to a single score.
            </div>
            <div class="aura-hero-pillrow">
                <span class="aura-hero-pill">{icon_svg("document-text", size=15)} Real Form 990 filings</span>
                <span class="aura-hero-pill">{icon_svg("chart-bar", size=15)} Deterministic financial engine</span>
                <span class="aura-hero-pill">{icon_svg("sparkles", size=15)} AI evidence critic</span>
                <span class="aura-hero-pill">{icon_svg("arrow-path", size=15)} Bounded self-correction</span>
            </div>
            <span class="aura-badge env-{env}" style="margin-top:6px;">{env}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
