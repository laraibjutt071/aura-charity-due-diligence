"""Error-state rendering for the Streamlit UI.

Never shows a raw stack trace or internal exception detail - only the
clean, secret-free user_message already produced by AURA's error
hierarchy (app.core.errors).
"""
import streamlit as st


def render_error_state(message: str) -> None:
    st.markdown(
        f"""
        <div class="aura-card" style="border-color: rgba(248, 113, 113, 0.35);">
            <div style="color:var(--aura-danger);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                ✗ Investigation Error
            </div>
            <div>{message}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
