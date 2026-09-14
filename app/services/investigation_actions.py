"""Deterministic execution of Phase 7 investigation actions.

Every action reuses an existing Phase 2/3/5 service - there is no second
ProPublica client, no second NewsAPI.org client, and no new HTTP logic
anywhere in this file. Every result explicitly distinguishes genuine new
evidence (`executed`) from a successful-but-empty retry (`no_new_evidence`)
from a real failure (`failed`) - never fabricating success.
"""
from datetime import datetime, timezone
from typing import Any

from app.core.errors import AuraError, FilingNotFoundError, InvestigationIdentityMismatchError
from app.core.logging import get_logger
from app.schemas.investigation import InvestigationAction, InvestigationActionResult
from app.services.filing_selection import select_filing
from app.services.filing_service import fetch_filings
from app.services.financial_metrics import compute_financial_metrics
from app.services.form990_parser import parse_financial_evidence
from app.services.news_investigation import investigate_news
from app.services.news_search import NewsSearchClient
from app.services.propublica_client import ProPublicaClient

logger = get_logger("services.investigation_actions")

# A broadened search doubles the prior window, capped here rather than
# growing unboundedly. On NewsAPI.org's free tier this has no practical
# effect beyond its own ~30-day server-side limit (see PHASE_5_REPORT.md) -
# the cap exists for correctness against any future/paid window.
_MAX_BROADENED_LOOKBACK_DAYS = 90


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _verify_identity_context(
    action: InvestigationAction, state: dict[str, Any], attempt: int, propublica_client: ProPublicaClient
) -> tuple[InvestigationActionResult, dict[str, Any]]:
    org = state.get("selected_organization") or {}
    verified_ein = org.get("ein")
    if not verified_ein:
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="failed", reason=action.reason,
                result_summary="No verified EIN is available to re-confirm.",
                error="Missing verified EIN.", executed_at=_now(),
            ),
            {},
        )

    try:
        reconfirmed = propublica_client.get_organization(verified_ein)
    except AuraError as exc:
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="failed", reason=action.reason,
                result_summary="Could not re-confirm organization identity.",
                error=exc.user_message, executed_at=_now(),
            ),
            {},
        )

    if reconfirmed is None:
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="no_new_evidence", reason=action.reason,
                result_summary="Organization record could not be re-confirmed for the verified EIN.",
                executed_at=_now(),
            ),
            {},
        )

    if reconfirmed.ein != verified_ein:
        # Defensive - should be unreachable, since get_organization is keyed
        # by the exact EIN requested. Never silently switch organizations.
        raise InvestigationIdentityMismatchError(
            log_detail=f"requested {verified_ein}, source returned {reconfirmed.ein}"
        )

    return (
        InvestigationActionResult(
            action_type=action.action_type, attempt=attempt, status="executed", reason=action.reason,
            result_summary=f"Reconfirmed organization identity via ProPublica: {reconfirmed.name} (EIN {verified_ein}).",
            executed_at=_now(),
        ),
        {},
    )


def _fetch_additional_filing(
    action: InvestigationAction, state: dict[str, Any], attempt: int, propublica_client: ProPublicaClient
) -> tuple[InvestigationActionResult, dict[str, Any]]:
    org = state.get("selected_organization") or {}
    ein = org.get("ein")
    current_filing = state.get("selected_filing")
    evidence_before = 1 if current_filing else 0

    if not ein:
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="failed", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before,
                result_summary="No verified EIN is available to fetch filings for.",
                error="Missing verified EIN.", executed_at=_now(),
            ),
            {},
        )

    try:
        _org, filings = fetch_filings(ein, propublica_client)
    except FilingNotFoundError:
        filings = []
    except AuraError as exc:
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="failed", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before,
                result_summary="Filing registry could not be reached.",
                error=exc.user_message, executed_at=_now(),
            ),
            {},
        )

    selection = select_filing(filings)
    new_filing = selection.selected_filing

    if new_filing is None or (current_filing and new_filing.filing_id == current_filing.get("filing_id")):
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="no_new_evidence", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before,
                result_summary="No newer or different usable filing was found for the verified EIN.",
                executed_at=_now(),
            ),
            {},
        )

    try:
        evidence = parse_financial_evidence(new_filing)
    except AuraError as exc:
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="failed", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before,
                result_summary="A newer filing was found but could not be parsed.",
                error=exc.user_message, executed_at=_now(),
            ),
            {},
        )

    metrics = compute_financial_metrics(evidence, new_filing)
    logger.info("Investigation action: found a different usable filing (%s)", new_filing.filing_id)

    return (
        InvestigationActionResult(
            action_type=action.action_type, attempt=attempt, status="executed", reason=action.reason,
            evidence_count_before=evidence_before, evidence_count_after=1, evidence_added=1,
            result_summary=f"Found and parsed a different usable filing (tax year {new_filing.filing_year}, Form {new_filing.form_type}).",
            executed_at=_now(),
        ),
        {
            "filings": [f.model_dump() for f in filings],
            "selected_filing": new_filing.model_dump(),
            "filing_status": selection.status,
            "filing_selection_reason": selection.selection_reason,
            "financial_evidence": evidence.model_dump(),
            "financial_evidence_status": "available",
            "financial_metrics": metrics.model_dump(),
            "financial_metrics_status": metrics.metrics_status,
        },
    )


def _run_news_search(
    action: InvestigationAction, state: dict[str, Any], attempt: int, news_client: NewsSearchClient, lookback_days: int
) -> tuple[InvestigationActionResult, dict[str, Any]]:
    org = state.get("selected_organization") or {}
    evidence_before = len(state.get("news_evidence", []))

    result, articles, evidence_list = investigate_news(
        org.get("name"), ein=org.get("ein"), city=org.get("city"), client=news_client, lookback_days=lookback_days,
    )

    if result.status == "failed":
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="failed", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before,
                result_summary="The news search could not be completed.",
                error=result.errors[-1] if result.errors else None, executed_at=_now(),
            ),
            {},
        )

    evidence_after = len(evidence_list)
    added = max(evidence_after - evidence_before, 0)
    state_updates = {
        "news_items": [a.model_dump() for a in articles],
        "news_evidence": [e.model_dump() for e in evidence_list],
        "news_investigation": result.model_dump(),
        "news_status": result.status,
        "news_errors": result.errors,
    }

    if added == 0:
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="no_new_evidence", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_after,
                result_summary="The search completed but found no additional relevant coverage.",
                executed_at=_now(),
            ),
            state_updates,
        )

    return (
        InvestigationActionResult(
            action_type=action.action_type, attempt=attempt, status="executed", reason=action.reason,
            evidence_count_before=evidence_before, evidence_count_after=evidence_after, evidence_added=added,
            result_summary=f"Found {added} additional relevant article(s).",
            executed_at=_now(),
        ),
        state_updates,
    )


def _verify_source_authenticity(
    action: InvestigationAction, state: dict[str, Any], attempt: int
) -> tuple[InvestigationActionResult, dict[str, Any]]:
    """Phase 11: verify the selected filing's document URL via the MCP
    gateway - the ONE call site in this project allowed to invoke
    `app.mcp.gateway.MCPGateway.execute()`. Never calls `app.mcp.client`/
    `app.mcp.server` directly, and never treats the MCP tool's output as
    anything other than data to record (see app/mcp/gateway.py's own
    "MCP output is untrusted" contract) - this function only classifies
    the *status* MCPGateway already validated, it adds no new trust.
    """
    from app.mcp.gateway import MCPGateway  # local import: keeps Phase 7's core loop decoupled from Phase 11

    filing = state.get("selected_filing") or {}
    document_url = filing.get("document_url")
    evidence_before = len(state.get("mcp_source_verifications", []))

    if not document_url:
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="no_new_evidence", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before,
                result_summary="No filing document URL is available to verify.",
                executed_at=_now(),
            ),
            {},
        )

    mcp_result = MCPGateway.execute("verify_source_url", {"url": document_url, "label": "filing_document"})

    if mcp_result.status == "success" and mcp_result.output:
        record = {
            "url": mcp_result.output.get("url"),
            "domain": mcp_result.output.get("domain"),
            "allowed": mcp_result.output.get("allowed"),
            "reason": mcp_result.output.get("reason"),
            "checked_at": mcp_result.output.get("checked_at"),
            "tool_name": mcp_result.tool_name,
            "mcp_server": mcp_result.provenance.mcp_server if mcp_result.provenance else None,
        }
        updates = {"mcp_source_verifications": [*state.get("mcp_source_verifications", []), record]}
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="executed", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before + 1, evidence_added=1,
                result_summary=f"Independently verified the filing document's source domain ({record['domain']}) via MCP.",
                executed_at=_now(),
            ),
            updates,
        )

    if mcp_result.status == "no_new_evidence" and mcp_result.output:
        # The tool ran successfully but the URL was NOT on the approved
        # allowlist - this is itself meaningful, safety-relevant
        # information, still recorded as evidence (never silently
        # dropped), just not counted as new *supporting* evidence.
        record = {
            "url": mcp_result.output.get("url"),
            "domain": mcp_result.output.get("domain"),
            "allowed": mcp_result.output.get("allowed"),
            "reason": mcp_result.output.get("reason"),
            "checked_at": mcp_result.output.get("checked_at"),
            "tool_name": mcp_result.tool_name,
            "mcp_server": mcp_result.provenance.mcp_server if mcp_result.provenance else None,
        }
        updates = {"mcp_source_verifications": [*state.get("mcp_source_verifications", []), record]}
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="no_new_evidence", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before + 1,
                result_summary=f"Source verification completed - the domain ({record['domain']}) is not on the approved allowlist.",
                executed_at=_now(),
            ),
            updates,
        )

    return (
        InvestigationActionResult(
            action_type=action.action_type, attempt=attempt, status="failed", reason=action.reason,
            evidence_count_before=evidence_before, evidence_count_after=evidence_before,
            result_summary="Source verification could not be completed.",
            error=mcp_result.error, executed_at=_now(),
        ),
        {},
    )


def _verify_profile_authenticity(
    action: InvestigationAction, state: dict[str, Any], attempt: int
) -> tuple[InvestigationActionResult, dict[str, Any]]:
    """The organization-profile counterpart to `_verify_source_authenticity()`
    above - identical shape and identical safety contract, verifying
    `selected_organization.profile_url` (a Candid/GuideStar link
    ProPublica itself reports) instead of a filing's `document_url`, via
    the separate `verify_profile_url` MCP tool and its own, independently
    audited domain allowlist (app/mcp/security.py::ALLOWED_PROFILE_DOMAINS).
    Appends to the exact same `mcp_source_verifications` state field -
    never a second evidence list - so it flows through the identical
    evidence-catalog/Critic-packet wiring with no additional code.
    """
    from app.mcp.gateway import MCPGateway  # local import: keeps Phase 7's core loop decoupled from Phase 11

    organization = state.get("selected_organization") or {}
    profile_url = organization.get("profile_url")
    evidence_before = len(state.get("mcp_source_verifications", []))

    if not profile_url:
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="no_new_evidence", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before,
                result_summary="No organization profile URL is available to verify.",
                executed_at=_now(),
            ),
            {},
        )

    mcp_result = MCPGateway.execute("verify_profile_url", {"url": profile_url, "label": "organization_profile"})

    if mcp_result.status == "success" and mcp_result.output:
        record = {
            "url": mcp_result.output.get("url"),
            "domain": mcp_result.output.get("domain"),
            "allowed": mcp_result.output.get("allowed"),
            "reason": mcp_result.output.get("reason"),
            "checked_at": mcp_result.output.get("checked_at"),
            "tool_name": mcp_result.tool_name,
            "mcp_server": mcp_result.provenance.mcp_server if mcp_result.provenance else None,
        }
        updates = {"mcp_source_verifications": [*state.get("mcp_source_verifications", []), record]}
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="executed", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before + 1, evidence_added=1,
                result_summary=f"Independently verified the organization's profile source domain ({record['domain']}) via MCP.",
                executed_at=_now(),
            ),
            updates,
        )

    if mcp_result.status == "no_new_evidence" and mcp_result.output:
        record = {
            "url": mcp_result.output.get("url"),
            "domain": mcp_result.output.get("domain"),
            "allowed": mcp_result.output.get("allowed"),
            "reason": mcp_result.output.get("reason"),
            "checked_at": mcp_result.output.get("checked_at"),
            "tool_name": mcp_result.tool_name,
            "mcp_server": mcp_result.provenance.mcp_server if mcp_result.provenance else None,
        }
        updates = {"mcp_source_verifications": [*state.get("mcp_source_verifications", []), record]}
        return (
            InvestigationActionResult(
                action_type=action.action_type, attempt=attempt, status="no_new_evidence", reason=action.reason,
                evidence_count_before=evidence_before, evidence_count_after=evidence_before + 1,
                result_summary=f"Profile verification completed - the domain ({record['domain']}) is not on the approved allowlist.",
                executed_at=_now(),
            ),
            updates,
        )

    return (
        InvestigationActionResult(
            action_type=action.action_type, attempt=attempt, status="failed", reason=action.reason,
            evidence_count_before=evidence_before, evidence_count_after=evidence_before,
            result_summary="Profile verification could not be completed.",
            error=mcp_result.error, executed_at=_now(),
        ),
        {},
    )


def execute_action(
    action: InvestigationAction,
    state: dict[str, Any],
    attempt: int,
    propublica_client: ProPublicaClient,
    news_client: NewsSearchClient,
) -> tuple[InvestigationActionResult, dict[str, Any]]:
    """Execute one allowlisted action. Returns (result, state_field_updates).

    `state_field_updates` is a dict of AuraState fields to merge into the
    graph state - empty when nothing changed. This function never raises
    for an ordinary tool failure (auth/timeout/connection); those are
    captured as `status="failed"` results instead, so a single failed
    action never crashes the investigation loop.
    """
    logger.info("Investigation action: executing %s (attempt %d)", action.action_type, attempt)

    if action.action_type == "verify_identity_context":
        return _verify_identity_context(action, state, attempt, propublica_client)

    if action.action_type == "fetch_additional_filing":
        return _fetch_additional_filing(action, state, attempt, propublica_client)

    if action.action_type == "search_recent_news":
        news_investigation = state.get("news_investigation") or {}
        lookback_days = (news_investigation.get("search_window") or {}).get("lookback_days", 30)
        return _run_news_search(action, state, attempt, news_client, lookback_days)

    if action.action_type == "broaden_news_search":
        news_investigation = state.get("news_investigation") or {}
        current_lookback = (news_investigation.get("search_window") or {}).get("lookback_days", 30)
        broadened = min(current_lookback * 2, _MAX_BROADENED_LOOKBACK_DAYS)
        return _run_news_search(action, state, attempt, news_client, broadened)

    if action.action_type == "verify_source_authenticity":
        return _verify_source_authenticity(action, state, attempt)

    if action.action_type == "verify_profile_authenticity":
        return _verify_profile_authenticity(action, state, attempt)

    # action_type == "stop" (or anything else) - nothing to execute.
    return (
        InvestigationActionResult(
            action_type=action.action_type, attempt=attempt, status="skipped", reason=action.reason,
            result_summary="No action was executed.", executed_at=_now(),
        ),
        {},
    )
