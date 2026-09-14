"""Deterministic investigation-action selection for Phase 7.

Claude's `CriticAssessment.recommended_next_investigation` is untrusted,
free-text guidance - it is never executed directly. This module reads
only the *structured* fields the Critic already validated
(`evidence_status`, `identity_consistency`, etc.) plus the deterministic
graph/service state (which filing was selected, whether the news search
failed vs. found nothing) to pick one allowlisted `InvestigationAction`.
Nothing here can produce an action type outside `InvestigationActionType`.

Priority order (highest first) - see PHASE_7_REPORT.md "Action Priority":
  1. identity consistency is uncertain/weak -> re-confirm identity context
  2. financial evidence is missing/errored, or the selected filing is
     outdated -> look for a newer filing
  3. the news search itself failed (not "found nothing", genuinely
     failed) -> retry the same search once (infrastructure retry)
  4. the Critic found conflicting evidence, or news search legitimately
     found nothing relevant -> broaden the news search window
  5. (Phase 11) the Critic rated source quality weak/unknown and a
     filing document URL exists to check -> verify_source_authenticity
     via the MCP gateway (only suggested when MCP is actually enabled -
     see app/mcp/gateway.py::is_mcp_enabled() - so a disabled/unconfigured
     MCP layer never wastes one of the loop's bounded retry attempts)
  6. the Critic rated source quality weak/unknown, no filing document
     URL exists, but the organization has a profile URL (Candid/
     GuideStar, via ProPublica) -> verify_profile_authenticity via the
     MCP gateway's separate `verify_profile_url` tool (same MCP-enabled
     gate as priority 5; mutually exclusive with it in practice since
     one requires a document_url and the other requires its absence)
  7. nothing safe left to try -> stop

Each action type may be attempted at most once per investigation run
(tracked via `action_history`) - this is the project's duplicate-action
prevention rule, chosen for simplicity and a hard guarantee against
infinite loops, over more elaborate per-parameter fingerprinting.
"""
from typing import Any

from app.schemas.critic import CriticAssessment
from app.schemas.investigation import InvestigationAction, InvestigationActionType

_UNSAFE_EVIDENCE_STATUSES = {"needs_more_evidence", "conflicting_evidence", "insufficient_evidence"}


def _mcp_source_verification_available() -> bool:
    """Whether the Phase 11 MCP gateway is enabled - checked defensively
    (never raises) so a missing/misconfigured MCP layer simply makes this
    action type never get suggested, rather than breaking planning."""
    try:
        from app.mcp.gateway import is_mcp_enabled

        return is_mcp_enabled()
    except Exception:
        return False


def _already_attempted(action_type: InvestigationActionType, action_history: list[dict[str, Any]]) -> bool:
    return any(entry.get("action_type") == action_type for entry in action_history)


def select_investigation_action(
    assessment: CriticAssessment,
    state: dict[str, Any],
    action_history: list[dict[str, Any]],
) -> InvestigationAction:
    """Return the next action to take, or an action_type of "stop"."""
    if assessment.evidence_status == "sufficient":
        return InvestigationAction(
            action_type="stop",
            reason="The Evidence Critic assessed the current evidence as sufficient.",
            priority=0,
        )

    candidates: list[tuple[bool, InvestigationActionType, str, str]] = [
        (
            assessment.identity_consistency in ("uncertain", "weak"),
            "verify_identity_context",
            "The Evidence Critic reported identity consistency as "
            f"'{assessment.identity_consistency}' - re-confirming the verified organization's details.",
            "selected_organization",
        ),
        (
            state.get("financial_evidence_status") in ("unavailable", "error")
            or (state.get("selected_filing") or {}).get("freshness_status") == "outdated",
            "fetch_additional_filing",
            "Financial evidence is unavailable or the selected filing is outdated - checking for a newer usable filing.",
            "selected_filing",
        ),
        (
            state.get("news_status") == "failed",
            "search_recent_news",
            "The news search itself failed (not merely empty) - retrying the same search once.",
            "news_investigation",
        ),
        (
            assessment.evidence_status == "conflicting_evidence"
            or state.get("news_status") == "no_results"
            or (
                assessment.evidence_status in _UNSAFE_EVIDENCE_STATUSES
                and (state.get("news_investigation") or {}).get("articles_relevant", 0) == 0
            ),
            "broaden_news_search",
            "News coverage is absent, conflicting, or insufficient - broadening the search window.",
            "news_investigation",
        ),
        (
            assessment.source_quality in ("weak", "unknown")
            and bool((state.get("selected_filing") or {}).get("document_url"))
            and _mcp_source_verification_available(),
            "verify_source_authenticity",
            f"The Evidence Critic rated source quality as '{assessment.source_quality}' - "
            "independently verifying the filing document's source domain via the approved MCP tool.",
            "selected_filing",
        ),
        (
            assessment.source_quality in ("weak", "unknown")
            and not bool((state.get("selected_filing") or {}).get("document_url"))
            and bool((state.get("selected_organization") or {}).get("profile_url"))
            and _mcp_source_verification_available(),
            "verify_profile_authenticity",
            f"The Evidence Critic rated source quality as '{assessment.source_quality}' and no filing "
            "document is available to check - independently verifying the organization's profile "
            "source domain via the approved MCP tool instead.",
            "selected_organization",
        ),
    ]

    for index, (condition, action_type, reason, target) in enumerate(candidates):
        if condition and not _already_attempted(action_type, action_history):
            return InvestigationAction(
                action_type=action_type,
                reason=reason,
                target=target,
                priority=index + 1,
                source="critic_recommendation" if assessment.evidence_gaps or assessment.recommended_next_investigation else "deterministic_fallback",
            )

    return InvestigationAction(
        action_type="stop",
        reason="No further safe, allowlisted investigation action addresses the identified evidence gaps "
        "(or every applicable action has already been attempted once this run).",
        priority=99,
    )
