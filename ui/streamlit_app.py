"""AURA Streamlit frontend.

Phase 1 established branding, layout, and the chat/activity UI shell.
Phase 2 connected the chat input to the real charity-identification
LangGraph workflow (intake -> charity_lookup -> resolve_identity). Phase 3
extended the same live stream to Form 990 filing retrieval (filing_fetch ->
filing_select -> filing_parse). Phase 4 added deterministic financial ratio
calculation (financial_health) and a metrics dashboard. Phase 5 added real
recent-news investigation (news_investigation). Phase 6 adds a Claude-backed
Evidence Critic (evidence_critic) that judges whether the assembled
evidence is sufficient/fresh/consistent enough for a later decision - it
never recommends donating or not donating, and never produces a risk
score; every status shown is the actual status the corresponding node
reported, never a simulated delay. A metric with missing inputs is always
shown as "Not calculable," never 0; news coverage always preserves whether
the source reported an allegation or a confirmed/official finding.
Phase 7 streams the bounded self-correction loop
(retry_decision/investigation_action) as it actually runs. Phase 8 adds
the final, explainable verdict (final_assessment) - one of Favorable /
Caution / Significant Concerns / Insufficient Evidence, with source-linked
reasons, limitations, and unresolved questions - never a "safe to
donate"/"do not donate" instruction and never a numeric risk/trust score.

Run with:
    streamlit run ui/streamlit_app.py
"""
import sys
from pathlib import Path

import streamlit as st

# Allow importing the `app` package when Streamlit's CWD isn't the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.graph import get_graph  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from ui.components.activity import render_agent_activity  # noqa: E402
from ui.components.chat import render_chat_input  # noqa: E402
from ui.components.critic_card import (  # noqa: E402
    render_conflicting_evidence,
    render_critic_card,
    render_critic_unavailable,
    render_evidence_gaps,
    render_key_findings,
    render_next_investigation,
)
from ui.components.empty_state import render_empty_state  # noqa: E402
from ui.components.errors import render_error_state  # noqa: E402
from ui.components.evidence_dashboard import render_evidence_dashboard  # noqa: E402
from ui.components.filing_card import render_filing_card  # noqa: E402
from ui.components.filing_history import render_filing_history  # noqa: E402
from ui.components.header import render_header  # noqa: E402
from ui.components.investigation_card import (  # noqa: E402
    render_investigation_history,
    render_investigation_summary,
)
from ui.components.metrics_dashboard import render_metrics_dashboard  # noqa: E402
from ui.components.verdict_card import (  # noqa: E402
    render_concerns,
    render_evidence_sources,
    render_final_assessment_unavailable,
    render_key_reasons,
    render_limitations,
    render_positive_indicators,
    render_unresolved_questions,
    render_verdict_card,
)
from ui.components.news_timeline import (  # noqa: E402
    render_news_evidence_list,
    render_news_no_results,
    render_news_partial,
    render_news_summary_counts,
    render_news_unavailable,
)
from ui.components.result_card import (  # noqa: E402
    render_ambiguous_candidates,
    render_not_found,
    render_verified_card,
)

st.set_page_config(
    page_title="AURA - Charity Due Diligence Agent",
    page_icon="🔎",
    layout="centered",
)


def load_css() -> None:
    css_path = Path(__file__).parent / "styles" / "aura.css"
    st.markdown(f"<style>{css_path.read_text()}</style>", unsafe_allow_html=True)


def _run_investigation(query: str) -> dict:
    """Stream the real LangGraph workflow, updating the UI as each node
    actually completes. Never marks a step done unless the corresponding
    node's status says so.
    """
    state: dict = {"user_query": query}
    graph = get_graph()

    with st.status("Investigating charity...", expanded=True) as status:
        st.write("🔍 Understanding request...")
        try:
            for update in graph.stream({"user_query": query}, stream_mode="updates"):
                node_name, partial = next(iter(update.items()))
                state.update(partial)

                if node_name == "intake":
                    node_status = partial.get("status")
                    if node_status == "intake_complete":
                        st.write("✓ Request understood")
                    elif node_status == "intake_empty_query":
                        st.write("✗ Please enter a charity name or EIN.")
                        status.update(label="Investigation stopped", state="error")
                    else:
                        errors = partial.get("errors", [])
                        st.write(f"✗ {errors[-1] if errors else 'Could not understand request.'}")
                        status.update(label="Investigation failed", state="error")

                elif node_name == "charity_lookup":
                    st.write("🔎 Searching nonprofit registry...")
                    node_status = partial.get("status")
                    if node_status == "lookup_complete":
                        count = len(partial.get("candidates", []))
                        st.write(f"✓ Organizations found ({count})" if count else "✓ Search complete")
                    else:
                        errors = partial.get("errors", [])
                        st.write(f"✗ {errors[-1] if errors else 'Charity registry error.'}")
                        status.update(label="Investigation failed", state="error")

                elif node_name == "resolve_identity":
                    st.write("🧠 Verifying organization identity...")
                    identity_status = partial.get("identity_status")
                    if identity_status == "verified":
                        st.write("✓ Charity identified")
                    elif identity_status == "ambiguous":
                        st.write("⚠ Multiple possible matches found")
                    else:
                        st.write("✗ No matching organization found")

                elif node_name == "filing_fetch":
                    st.write("📄 Retrieving Form 990 filings...")
                    node_status = partial.get("status")
                    if node_status == "filing_fetch_complete":
                        count = len(partial.get("filings", []))
                        st.write(f"✓ Filings retrieved ({count})" if count else "○ No filings on record")
                    else:
                        errors = partial.get("filing_errors", [])
                        st.write(f"✗ {errors[-1] if errors else 'Filing registry error.'}")
                        status.update(label="Investigation failed", state="error")

                elif node_name == "filing_select":
                    st.write("🗂️ Selecting the best usable filing...")
                    filing_status = partial.get("filing_status")
                    if filing_status == "selected":
                        st.write("✓ Usable filing selected")
                    else:
                        st.write(f"○ {partial.get('filing_selection_reason', 'No usable filing available.')}")

                elif node_name == "filing_parse":
                    st.write("🧮 Extracting financial evidence...")
                    evidence_status = partial.get("financial_evidence_status")
                    if evidence_status == "available":
                        st.write("✓ Financial evidence ready")
                    elif evidence_status == "error":
                        errors = partial.get("filing_errors", [])
                        st.write(f"✗ {errors[-1] if errors else 'Could not parse filing data.'}")
                        status.update(label="Investigation failed", state="error")
                    else:
                        st.write("○ No financial evidence available")

                elif node_name == "financial_health":
                    st.write("📊 Calculating financial metrics...")
                    metrics_status = partial.get("financial_metrics_status")
                    if metrics_status == "calculated":
                        st.write("✓ All metrics calculated")
                    elif metrics_status == "partial":
                        st.write("✓ Some metrics calculated (others not calculable from this filing)")
                    else:
                        st.write("○ No metrics calculable from available evidence")

                elif node_name == "news_investigation":
                    st.write("🔎 Searching recent news...")
                    news_status = partial.get("news_status")
                    if news_status == "completed":
                        count = partial.get("news_investigation", {}).get("articles_relevant", 0)
                        st.write(f"✓ News evidence ready ({count} relevant article(s))")
                    elif news_status == "no_results":
                        st.write("✓ No relevant recent news found")
                    elif news_status == "partial":
                        st.write("⚠ Partial news investigation")
                    else:
                        errors = partial.get("news_errors", [])
                        st.write(f"✗ {errors[-1] if errors else 'News investigation unavailable.'}")

                elif node_name == "evidence_critic":
                    attempt_label = f" (attempt {partial.get('retry_count', 0) + 1})" if partial.get("retry_count") else ""
                    st.write(f"🧠 AURA is reviewing the evidence{attempt_label}...")
                    critic_status = partial.get("critic_status")
                    if critic_status == "completed":
                        evidence_status = partial.get("critic_assessment", {}).get("evidence_status")
                        st.write(f"✓ Evidence assessment complete ({evidence_status.replace('_', ' ')})")
                    else:
                        errors = partial.get("critic_errors", [])
                        st.write(f"✗ {errors[-1] if errors else 'Evidence assessment unavailable.'}")

                elif node_name == "retry_decision":
                    retry_status = partial.get("retry_status")
                    if retry_status == "action_selected":
                        action = partial.get("selected_action", {})
                        st.write(f"🔁 Self-correction: investigating further ({action.get('action_type', '')})")
                    else:
                        st.write("✓ Self-correction loop decided no further investigation is needed")

                elif node_name == "investigation_action":
                    result = partial.get("last_action_result", {})
                    action_label = result.get("action_type", "action")
                    result_status = result.get("status")
                    if result_status == "executed":
                        st.write(f"✓ {action_label}: new evidence found")
                    elif result_status == "no_new_evidence":
                        st.write(f"○ {action_label}: no new evidence found")
                    else:
                        st.write(f"✗ {action_label}: {result.get('error') or 'action failed'}")

                elif node_name == "final_assessment":
                    st.write("🔎 AURA is preparing the final assessment...")
                    final_assessment_status = partial.get("final_assessment_status")
                    if final_assessment_status == "completed":
                        verdict_label = (partial.get("final_verdict") or {}).get("verdict", "unknown")
                        st.write(f"✓ Final assessment complete ({verdict_label.replace('_', ' ')})")
                    else:
                        errors = partial.get("final_assessment_errors", [])
                        st.write(f"✗ {errors[-1] if errors else 'Final assessment unavailable.'}")
        except Exception:
            status.update(label="Investigation failed", state="error")
            state["status"] = "graph_error"
            return state

        final_identity = state.get("identity_status")
        evidence_status = state.get("financial_evidence_status")
        metrics_status = state.get("financial_metrics_status")
        news_status = state.get("news_status")
        critic_status = state.get("critic_status")
        retry_status = state.get("retry_status")
        final_assessment_status = state.get("final_assessment_status")
        if final_identity == "verified" and final_assessment_status == "completed":
            verdict_label = (state.get("final_verdict") or {}).get("verdict", "").replace("_", " ")
            status.update(label=f"Final assessment complete ({verdict_label})", state="complete")
        elif final_identity == "verified" and final_assessment_status == "unavailable":
            status.update(label="Investigation complete - final assessment unavailable", state="complete")
        elif final_identity == "verified" and retry_status in ("completed", "max_retries_reached", "stopped"):
            status.update(label="Investigation complete (self-correction loop finished)", state="complete")
        elif final_identity == "verified" and critic_status == "completed":
            status.update(label="Evidence assessment complete", state="complete")
        elif final_identity == "verified" and critic_status == "unavailable":
            status.update(label="Investigation complete - evidence assessment unavailable", state="complete")
        elif final_identity == "verified" and news_status == "completed":
            status.update(label="Investigation complete - news evidence found", state="complete")
        elif final_identity == "verified" and news_status == "no_results":
            status.update(label="Investigation complete - no relevant news found", state="complete")
        elif final_identity == "verified" and news_status in ("failed", "partial"):
            status.update(label="Investigation complete - news search incomplete", state="complete")
        elif final_identity == "verified" and metrics_status in ("calculated", "partial"):
            status.update(label="Financial evidence and metrics ready", state="complete")
        elif final_identity == "verified" and evidence_status == "available":
            status.update(label="Financial evidence ready (no metrics calculable)", state="complete")
        elif final_identity == "verified":
            status.update(label="Investigation complete (no filing evidence)", state="complete")
        elif final_identity == "ambiguous":
            status.update(label="Multiple possible matches found", state="complete")
        elif final_identity == "not_found":
            status.update(label="No match found", state="complete")
        else:
            status.update(label="Investigation stopped", state="error")

    return state


def _render_result(state: dict) -> None:
    identity_status = state.get("identity_status")

    if identity_status == "verified":
        render_verified_card(
            state["selected_organization"], state.get("identity_reasons", []), state.get("identity_confidence", "LOW")
        )

        financial_evidence_status = state.get("financial_evidence_status")
        selected_filing = state.get("selected_filing")
        if financial_evidence_status == "available" and selected_filing:
            st.markdown(
                "I verified the organization and retrieved its latest available Form 990 "
                "evidence. Here are the underlying financial facts."
            )
            render_filing_card(
                state["selected_organization"].get("name"),
                selected_filing,
                state.get("filing_selection_reason", ""),
            )
            render_evidence_dashboard(state["financial_evidence"])

            if state.get("financial_metrics_status") in ("calculated", "partial"):
                render_metrics_dashboard(state["financial_metrics"])

            render_filing_history(state.get("filings", []), selected_filing.get("filing_id"))
        elif financial_evidence_status == "error":
            errors = state.get("filing_errors", [])
            render_error_state(errors[-1] if errors else "AURA could not retrieve financial filing data.")
        else:
            st.markdown(
                '<div class="aura-card aura-empty-state">'
                '<div class="aura-empty-icon">📄</div>'
                '<div class="aura-empty-title">No Form 990 evidence available</div>'
                f'<div>{state.get("filing_selection_reason") or "No usable filing was found in the registry for this organization."}</div>'
                "</div>",
                unsafe_allow_html=True,
            )

        news_status = state.get("news_status")
        if news_status is not None:
            st.markdown("**Recent News Investigation**")
            investigation = state.get("news_investigation") or {}
            render_news_summary_counts(
                investigation.get("articles_found", 0), investigation.get("articles_relevant", 0)
            )
            if news_status == "completed":
                render_news_evidence_list(state.get("news_evidence", []))
            elif news_status == "no_results":
                render_news_no_results()
            elif news_status == "partial":
                render_news_partial(state.get("news_errors", []))
                render_news_evidence_list(state.get("news_evidence", []))
            else:
                render_news_unavailable(state.get("news_errors", []))

        critic_status = state.get("critic_status")
        if critic_status is not None:
            st.markdown("**AURA Evidence Review**")
            if critic_status == "completed":
                assessment = state["critic_assessment"]
                render_critic_card(assessment)
                render_conflicting_evidence(assessment)
                render_key_findings(assessment)
                render_evidence_gaps(assessment)
                render_next_investigation(assessment)
            else:
                render_critic_unavailable(state.get("critic_errors", []))

        retry_status = state.get("retry_status")
        if retry_status is not None:
            render_investigation_history(state.get("investigation_history", []))
            render_investigation_summary(state)

        final_assessment_status = state.get("final_assessment_status")
        if final_assessment_status is not None:
            st.markdown("**AURA Final Assessment**")
            if final_assessment_status == "completed":
                verdict = state["final_verdict"]
                catalog_by_id = {e["evidence_id"]: e for e in state.get("evidence_catalog", [])}
                render_verdict_card(verdict)
                render_key_reasons(verdict, catalog_by_id)
                render_concerns(verdict, catalog_by_id)
                render_positive_indicators(verdict, catalog_by_id)
                render_limitations(verdict)
                render_unresolved_questions(verdict)
                render_evidence_sources(verdict)
            else:
                render_final_assessment_unavailable(state.get("final_assessment_errors", []))

        if final_assessment_status is not None:
            active_index = 8
        elif retry_status is not None:
            active_index = 7
        elif critic_status is not None:
            active_index = 6
        elif news_status is not None:
            active_index = 5
        elif state.get("financial_metrics_status") is not None:
            active_index = 4
        elif financial_evidence_status:
            active_index = 3
        else:
            active_index = 2
        render_agent_activity(active_index=active_index)
    elif identity_status == "ambiguous":
        render_ambiguous_candidates(state.get("candidates", []))
        render_agent_activity(active_index=2)
    elif identity_status == "not_found":
        render_not_found()
        render_agent_activity(active_index=2)
    else:
        errors = state.get("errors", []) or state.get("filing_errors", [])
        message = errors[-1] if errors else "AURA could not process that request."
        render_error_state(message)
        render_agent_activity(active_index=0)


def main() -> None:
    load_css()

    try:
        settings = get_settings()
        env = settings.app_env
    except RuntimeError:
        env = "development"

    render_header(env=env)

    if "aura_last_state" not in st.session_state:
        st.session_state.aura_last_state = None

    query = render_chat_input()

    if query:
        st.session_state.aura_last_state = _run_investigation(query)

    if st.session_state.aura_last_state is None:
        render_empty_state()
        render_agent_activity(active_index=None)
    else:
        _render_result(st.session_state.aura_last_state)


if __name__ == "__main__":
    main()
