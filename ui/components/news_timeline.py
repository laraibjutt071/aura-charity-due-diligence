"""Recent news timeline and result-state rendering - Phase 5.

The three outcome states (no relevant news / investigation unavailable /
relevant coverage found) are rendered with deliberately different
wording, per the project's core trust principle: "no results" is never
displayed as "no controversy," and a failed search is never displayed as
a clean result.
"""
from typing import Optional

import streamlit as st

from ui.components.icons import icon_svg
from ui.components.news_card import render_news_card


def render_news_evidence_list(evidence: list[dict], evidence_catalog: Optional[list[dict]] = None) -> None:
    """A simple reverse-chronological list of relevant coverage.

    `evidence_catalog` (Phase 8's `state["evidence_catalog"]`) is used only
    to look up each article's existing `NEWS-00N` evidence_id by matching
    its real URL - never to invent a new ID.
    """
    if not evidence:
        return

    url_to_evidence_id = {
        e["source_url"]: e["evidence_id"]
        for e in (evidence_catalog or [])
        if e.get("evidence_type") == "news" and e.get("source_url")
    }

    sorted_evidence = sorted(
        evidence, key=lambda e: e["article"].get("published_at") or "", reverse=True
    )
    st.markdown("**Recent Coverage**")
    for item in sorted_evidence:
        article_url = item.get("article", {}).get("url")
        render_news_card(item, evidence_id=url_to_evidence_id.get(article_url))


def render_news_no_results() -> None:
    st.markdown(
        f"""
        <div class="aura-card aura-empty-state">
            <div class="aura-empty-icon">{icon_svg("newspaper", size=34, stroke_width=1.5)}</div>
            <div class="aura-empty-title">No relevant recent news found</div>
            <div>
                AURA searched the configured news sources for the selected time window.<br>
                This does not mean that no controversy exists - it means no relevant
                coverage was returned by this investigation.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_news_unavailable(errors: list[str]) -> None:
    detail = errors[-1] if errors else "The search could not be completed."
    st.markdown(
        f"""
        <div class="aura-card" style="border-color: rgba(248, 113, 113, 0.35);">
            <div style="color:var(--aura-danger);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                News investigation unavailable
            </div>
            <div>AURA could not complete the external news search. Financial evidence
            remains available separately.</div>
            <div class="aura-chat-hint" style="margin-top:8px;">{detail}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_news_partial(errors: list[str]) -> None:
    st.markdown(
        f"""
        <div class="aura-card" style="border-color: rgba(251, 191, 36, 0.35);">
            <div style="color:var(--aura-warning);font-size:0.78rem;font-weight:700;
                        letter-spacing:0.06em;text-transform:uppercase;margin-bottom:6px;">
                Partial investigation
            </div>
            <div>Some news results were retrieved, but part of the investigation
            did not complete successfully.</div>
            <div class="aura-chat-hint" style="margin-top:8px;">{"; ".join(errors) if errors else ""}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_news_summary_counts(articles_found: int, articles_relevant: int) -> None:
    st.markdown(
        f'<div class="aura-chat-hint">'
        f"Articles found: {articles_found} &middot; Relevant articles: {articles_relevant}"
        f"</div>",
        unsafe_allow_html=True,
    )
