"""AURA Streamlit frontend - a chat-style investigation thread.

Phases 1-8 built the underlying agentic pipeline (intake -> charity_lookup
-> resolve_identity -> filing_fetch -> filing_select -> filing_parse ->
financial_health -> news_investigation -> evidence_critic -> retry_decision
-> [investigation_action -> evidence_critic]* -> final_assessment). None
of that pipeline logic changes here - this module only decides how its
output is PRESENTED: as a real, multi-turn chat thread rather than a
single "one investigation at a time" dashboard.

  - `st.chat_input` at the bottom of the page accepts a charity name,
    EIN, or free-form due-diligence question, exactly like any chat
    product. The Prompt Library (ui/components/prompt_library.py)
    stages a template into a small editable composer row above the
    chat box instead (ui/components/investigation_form.py) - Streamlit's
    `st.chat_input` cannot be pre-populated, so this is the closest
    equivalent to "fill in a suggested question, then edit and send."
  - Every question the user submits becomes one conversation turn,
    persisted in `st.session_state["chat_history"]` as
    `{"query": str, "state": dict}`: a `st.chat_message("user")` bubble
    with the question, followed by a `st.chat_message("assistant")`
    bubble containing the FULL existing investigation dashboard for
    that turn - the real-time pipeline status
    (ui/components/investigation_status.py), and, once identity
    resolves, the same eight result tabs (Identity, Filing, Financial,
    News, Evidence Critic, Investigation Timeline, Evidence Catalog,
    Final Verdict) Phase 9 already built. `render_dashboard()` itself is
    unchanged - only its caller now runs it once per turn instead of
    once per session.
  - Past turns are replayed read-only from `chat_history` on every
    rerun; nothing about an old turn is ever re-computed or mutated.

CRITICAL invariant carried over unchanged from every prior phase: the
LangGraph workflow (and therefore the Phase 8 final_assessment Claude
call) is invoked ONLY on the exact Streamlit rerun where the user just
submitted a NEW question - via `st.chat_input` or the composer's Send
button. Every other rerun of this script - an expander toggle, a tab
switch, a page refresh within the same session - replays
`st.session_state["chat_history"]` as-is and never re-invokes the
graph for any past turn. This is verified directly by
tests/test_streamlit_refresh_safety.py using streamlit.testing.v1.AppTest
against a call-counting fake graph.
"""
import sys
from pathlib import Path

import streamlit as st

# Allow importing the `app` package when Streamlit's CWD isn't the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.graph import get_graph  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.observability import get_observability_status, traced_investigation  # noqa: E402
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
from ui.components.evidence_catalog_panel import render_evidence_catalog  # noqa: E402
from ui.components.evidence_dashboard import render_evidence_dashboard  # noqa: E402
from ui.components.filing_card import render_filing_card  # noqa: E402
from ui.components.filing_history import render_filing_history  # noqa: E402
from ui.components.header import render_header, render_ticker  # noqa: E402
from ui.components.icons import icon_svg  # noqa: E402
from ui.components.investigation_card import (  # noqa: E402
    render_investigation_history,
    render_investigation_summary,
)
from ui.components.investigation_form import render_staged_prompt_composer  # noqa: E402
from ui.chat_persistence import clear_chat_history, load_chat_history, save_chat_history  # noqa: E402
from ui.components.investigation_status import render_investigation_status  # noqa: E402
from ui.components.metrics_dashboard import render_metrics_dashboard  # noqa: E402
from ui.components.prompt_library import apply_pending_prompt, render_prompt_library  # noqa: E402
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
from ui.components.verdict_card import (  # noqa: E402
    render_concerns,
    render_evidence_sources,
    render_final_assessment_unavailable,
    render_key_reasons,
    render_limitations,
    render_positive_indicators,
    render_unresolved_questions,
    render_verdict_card,
    render_verdict_explanation,
)

st.set_page_config(
    page_title="AURA - Charity Due Diligence Agent",
    page_icon="🔎",
    layout="wide",
)


def load_css() -> None:
    css_path = Path(__file__).parent / "styles" / "aura.css"
    st.markdown(f"<style>{css_path.read_text()}</style>", unsafe_allow_html=True)


def _catalog_by_id(state: dict) -> dict:
    return {e["evidence_id"]: e for e in state.get("evidence_catalog", [])}


def _evidence_id_for(state: dict, evidence_type: str) -> str | None:
    for entry in state.get("evidence_catalog", []):
        if entry.get("evidence_type") == evidence_type:
            return entry.get("evidence_id")
    return None


def run_investigation(query: str) -> dict:
    """Stream the real LangGraph workflow, updating the UI as each node
    actually completes. Never marks a step done unless the corresponding
    node's status says so, and never sleeps or fabricates progress.

    Called ONLY from the exact rerun where the user just clicked "Start
    Investigation" - see the module docstring and
    tests/test_streamlit_refresh_safety.py.
    """
    state: dict = {"user_query": query}
    graph = get_graph()

    # Phase 10: one LangSmith trace per investigation (a no-op when
    # tracing is disabled/unconfigured - see app/observability/tracing.py).
    # Every node the graph actually runs nests under this span
    # automatically; this context manager never invokes the graph itself
    # and never runs when `run_investigation` isn't called, so it cannot
    # affect Phase 9's refresh-safety guarantee.
    with traced_investigation("AURA Investigation") as investigation_trace, \
         st.status("Investigating charity...", expanded=True) as status:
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
            investigation_trace.set_outcome(status="graph_error")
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

        investigation_trace.set_outcome(
            identity_status=final_identity,
            organization_ein=(state.get("selected_organization") or {}).get("ein"),
            critic_status=critic_status,
            retry_status=retry_status,
            retry_count=state.get("retry_count"),
            final_assessment_status=final_assessment_status,
            final_verdict=(state.get("final_verdict") or {}).get("verdict"),
        )

    return state


def _render_identity_tab(state: dict) -> None:
    render_verified_card(
        state["selected_organization"],
        state.get("identity_reasons", []),
        state.get("identity_confidence", "LOW"),
        evidence_id=_evidence_id_for(state, "organization"),
    )


def _render_filing_tab(state: dict) -> None:
    financial_evidence_status = state.get("financial_evidence_status")
    selected_filing = state.get("selected_filing")
    if financial_evidence_status == "available" and selected_filing:
        render_filing_card(
            state["selected_organization"].get("name"),
            selected_filing,
            state.get("filing_selection_reason", ""),
            evidence_id=_evidence_id_for(state, "filing"),
        )
        render_evidence_dashboard(state["financial_evidence"])
        with st.expander("Raw structured filing evidence"):
            st.json(state["financial_evidence"])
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


def _render_financial_tab(state: dict) -> None:
    if state.get("financial_metrics_status") in ("calculated", "partial"):
        render_metrics_dashboard(state["financial_metrics"], evidence_id=_evidence_id_for(state, "financial_metric"))
    else:
        st.markdown(
            '<div class="aura-card aura-empty-state">'
            '<div class="aura-empty-icon">📊</div>'
            '<div class="aura-empty-title">No financial metrics are calculable</div>'
            "<div>This is neither a positive nor a negative signal on its own - it means the "
            "underlying filing evidence needed for these ratios is not available.</div>"
            "</div>",
            unsafe_allow_html=True,
        )


def _render_news_tab(state: dict) -> None:
    news_status = state.get("news_status")
    if news_status is None:
        st.markdown('<div class="aura-chat-hint">News investigation did not run for this identity.</div>', unsafe_allow_html=True)
        return

    investigation = state.get("news_investigation") or {}
    render_news_summary_counts(investigation.get("articles_found", 0), investigation.get("articles_relevant", 0))
    if news_status == "completed":
        render_news_evidence_list(state.get("news_evidence", []), state.get("evidence_catalog", []))
    elif news_status == "no_results":
        render_news_no_results()
    elif news_status == "partial":
        render_news_partial(state.get("news_errors", []))
        render_news_evidence_list(state.get("news_evidence", []), state.get("evidence_catalog", []))
    else:
        render_news_unavailable(state.get("news_errors", []))


def _render_critic_tab(state: dict) -> None:
    critic_status = state.get("critic_status")
    if critic_status is None:
        st.markdown('<div class="aura-chat-hint">The evidence critic did not run for this identity.</div>', unsafe_allow_html=True)
        return
    if critic_status == "completed":
        assessment = state["critic_assessment"]
        render_critic_card(assessment)
        render_conflicting_evidence(assessment)
        render_key_findings(assessment)
        render_evidence_gaps(assessment)
        render_next_investigation(assessment)
    else:
        render_critic_unavailable(state.get("critic_errors", []))


def _render_timeline_tab(state: dict) -> None:
    retry_status = state.get("retry_status")
    if retry_status is None:
        st.markdown('<div class="aura-chat-hint">The self-correction loop did not run for this identity.</div>', unsafe_allow_html=True)
        return
    render_investigation_history(state.get("investigation_history", []))
    render_investigation_summary(state)
    _render_tool_integrations_section(state)


def _render_tool_integrations_section(state: dict) -> None:
    """Small, optional Phase 11 section: whether MCP tool integration is
    enabled, and any tool activity from THIS investigation only (never a
    server URL, transport detail, or credential - see
    app/mcp/registry.py::list_public_tool_metadata()). Purely
    informational - never gates any other tab, never re-runs anything."""
    try:
        from app.mcp.gateway import is_mcp_enabled
        mcp_enabled = is_mcp_enabled()
    except Exception:
        mcp_enabled = False

    verifications = state.get("mcp_source_verifications") or []

    st.markdown("---")
    st.markdown("**Tool Integrations (MCP)**")
    if not mcp_enabled:
        st.caption("⚪ MCP tool integration is not enabled for this deployment.")
        return

    st.caption("🟢 MCP tool integration enabled - approved tool: verify_source_url")
    if not verifications:
        st.caption("No MCP tool calls were made during this investigation.")
        return

    for verification in verifications:
        icon = "✅" if verification.get("allowed") else "⚠️"
        domain = verification.get("domain", "unknown domain")
        reason = verification.get("reason", "")
        st.caption(f"{icon} verify_source_url → {domain}: {reason}")


def _render_catalog_tab(state: dict) -> None:
    render_evidence_catalog(state.get("evidence_catalog"))


def _render_verdict_tab(state: dict) -> None:
    final_assessment_status = state.get("final_assessment_status")
    if final_assessment_status is None:
        st.markdown('<div class="aura-chat-hint">The final assessment did not run for this identity.</div>', unsafe_allow_html=True)
        return
    if final_assessment_status == "completed":
        verdict = state["final_verdict"]
        catalog_by_id = _catalog_by_id(state)
        render_verdict_card(verdict)
        render_verdict_explanation(verdict, catalog_by_id)
        render_key_reasons(verdict, catalog_by_id)
        render_concerns(verdict, catalog_by_id)
        render_positive_indicators(verdict, catalog_by_id)
        render_limitations(verdict)
        render_unresolved_questions(verdict)
        render_evidence_sources(verdict)
    else:
        render_final_assessment_unavailable(state.get("final_assessment_errors", []))


def render_dashboard(state: dict) -> None:
    """Render the persisted investigation result. Pure rendering - never
    invokes the graph, never calls Claude, never mutates `state`."""
    identity_status = state.get("identity_status")

    render_investigation_status(state)

    if identity_status == "verified":
        tabs = st.tabs(
            [
                "Identity",
                "Filing Intelligence",
                "Financial Analysis",
                "News",
                "Evidence Critic",
                "Investigation Timeline",
                "Evidence Catalog",
                "Final Verdict",
            ]
        )
        with tabs[0]:
            _render_identity_tab(state)
        with tabs[1]:
            _render_filing_tab(state)
        with tabs[2]:
            _render_financial_tab(state)
        with tabs[3]:
            _render_news_tab(state)
        with tabs[4]:
            _render_critic_tab(state)
        with tabs[5]:
            _render_timeline_tab(state)
        with tabs[6]:
            _render_catalog_tab(state)
        with tabs[7]:
            _render_verdict_tab(state)
    elif identity_status == "ambiguous":
        render_ambiguous_candidates(state.get("candidates", []))
    elif identity_status == "not_found":
        render_not_found()
    else:
        errors = state.get("errors", []) or state.get("filing_errors", [])
        message = errors[-1] if errors else "AURA could not process that request."
        render_error_state(message)


def _render_observability_indicator() -> None:
    """Purely informational - never gates any feature on LangSmith being
    available, and never exposes the API key or endpoint."""
    try:
        status = get_observability_status()
    except RuntimeError:
        return

    if status.enabled:
        icon = icon_svg("check-circle", size=13, stroke_width=2, color="var(--aura-accent)")
        st.caption(f"{icon} Observability: LangSmith tracing enabled (project: {status.project})", unsafe_allow_html=True)
    else:
        icon = icon_svg("no-symbol", size=13, stroke_width=2, color="var(--aura-text-muted)")
        st.caption(f"{icon} Observability: local tracing only (LangSmith not configured)", unsafe_allow_html=True)


def main() -> None:
    load_css()

    try:
        settings = get_settings()
        env = settings.app_env
    except RuntimeError:
        env = "development"

    render_header(env=env)
    render_ticker()
    _render_observability_indicator()

    # Restore a persisted conversation the first time THIS session sees
    # one - never on later reruns, and never overwriting an in-progress
    # session's own history (see ui/chat_persistence.py: this is a local,
    # single-user convenience, not a per-visitor sync mechanism).
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = load_chat_history()

    # The Prompt Library only ever stages text into the composer's own
    # widget key - `apply_pending_prompt()` must run before
    # `render_staged_prompt_composer()` instantiates that widget this
    # rerun (Streamlit's own rule for pre-populating a widget from a
    # different widget's callback). Neither call can invoke the graph:
    # render_prompt_library()'s buttons only write to st.session_state,
    # never call run_investigation().
    apply_pending_prompt()
    with st.sidebar:
        if st.session_state.chat_history:
            if st.button("Clear conversation", key="aura_clear_chat", use_container_width=True):
                st.session_state.chat_history = []
                clear_chat_history()
                st.rerun()
            st.markdown("---")
        render_prompt_library()

    # Replay every past turn read-only: a user bubble with the question,
    # an assistant bubble with that turn's full investigation dashboard.
    # Nothing here re-invokes the graph - `render_dashboard()` is pure
    # rendering, exactly as it always was.
    for turn in st.session_state.chat_history:
        with st.chat_message("user"):
            st.markdown(turn["query"])
        with st.chat_message("assistant"):
            render_dashboard(turn["state"])

    # `st.chat_input` always renders pinned to the bottom of the page no
    # matter where it's called from, so calling it here (before deciding
    # whether to show the empty-state welcome) doesn't move it - but it
    # DOES let `query` be known before that decision, so the welcome
    # message never has to render on the exact same pass as someone's
    # very first real question.
    query = render_staged_prompt_composer()
    chat_query = st.chat_input(
        'Ask about a charity, e.g. "American Red Cross" or EIN 53-0196605',
        key="aura_query_input",
    )
    if chat_query and chat_query.strip():
        query = chat_query.strip()

    if not st.session_state.chat_history and not query:
        with st.chat_message("assistant"):
            render_empty_state()

    # This is the ONLY place the graph is ever invoked. `query` is
    # non-None only on the exact rerun the user just submitted a NEW
    # question (via chat_input or the composer's Send button) - every
    # other rerun (tab switch, expander toggle, page refresh within this
    # session) leaves it None, so `chat_history` above is replayed as-is
    # without re-running anything, including the Phase 8 final assessment.
    if query:
        with st.chat_message("user"):
            st.markdown(query)
        with st.chat_message("assistant"):
            state = run_investigation(query)
            render_dashboard(state)
        st.session_state.chat_history.append({"query": query, "state": state})
        save_chat_history(st.session_state.chat_history)


if __name__ == "__main__":
    main()
