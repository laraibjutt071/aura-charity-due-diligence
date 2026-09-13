"""Filing history list - Phase 3.

Shows which filings exist and which one was selected, as plain facts.
Never computes or states a trend ("revenue increased") - that is Phase 4.
"""
import streamlit as st


def render_filing_history(filings: list[dict], selected_filing_id: str | None) -> None:
    if not filings:
        return

    sorted_filings = sorted(
        filings, key=lambda f: (f.get("filing_year") or -1, f.get("tax_period") or ""), reverse=True
    )

    st.markdown('<div class="aura-card">', unsafe_allow_html=True)
    st.markdown("**Filing History**")
    st.markdown('<div class="aura-step-list">', unsafe_allow_html=True)
    for f in sorted_filings:
        is_selected = f.get("filing_id") == selected_filing_id
        if is_selected:
            tag, dot_class = "Selected", "done"
        elif f.get("available"):
            tag, dot_class = "Available", "pending"
        else:
            tag, dot_class = "No structured data", "pending"

        year = f.get("filing_year", "Unknown year")
        form = f.get("form_type", "unknown")
        st.markdown(
            f"""
            <div class="aura-step">
                <div class="aura-step-dot {dot_class}"></div>
                <div class="aura-step-label">{year} — Form {form} — {tag}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.markdown("</div></div>", unsafe_allow_html=True)
