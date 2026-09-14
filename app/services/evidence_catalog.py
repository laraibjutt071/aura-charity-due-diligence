"""Deterministic evidence-reference catalog for Phase 8.

Claude's final assessment may only *cite* an `evidence_id` from the
catalog this module builds - it can never invent one, since every ID,
title, source, URL, and date here is generated in plain Python from
evidence Phases 2-7 already assembled and verified. This is the same
"AURA decides identifiers, Claude only reasons over them" principle
`app/services/investigation_planner.py` already established for actions.
"""
from typing import Any

from app.schemas.verdict import EvidenceReference


def build_evidence_catalog(state: dict[str, Any]) -> list[EvidenceReference]:
    """Build the ordered list of citable evidence references for `state`.

    IDs are stable within one investigation (ORG-001, FILING-001, FIN-001,
    NEWS-001, NEWS-002, ..., CRITIC-001, INVESTIGATION-001, ...) but are
    not guaranteed stable across investigations/re-runs - they exist only
    to let one final assessment traceably cite the evidence it used.
    """
    catalog: list[EvidenceReference] = []

    organization = state.get("selected_organization")
    if organization:
        location = " ".join(
            part for part in (organization.get("city"), organization.get("state")) if part
        )
        catalog.append(
            EvidenceReference(
                evidence_id="ORG-001",
                evidence_type="organization",
                title=organization.get("name") or "Organization record",
                source="ProPublica Nonprofit Explorer",
                source_url=None,
                date=None,
                summary=f"EIN {organization.get('ein', 'unknown')}" + (f", {location}" if location else ""),
            )
        )

    exemption_status = (organization or {}).get("exemption_status")
    if exemption_status:
        catalog.append(
            EvidenceReference(
                evidence_id="TAXSTATUS-001",
                evidence_type="tax_exemption_status",
                title="IRS tax-exemption & deductibility status",
                source="IRS Exempt Organizations Business Master File (via ProPublica Nonprofit Explorer)",
                source_url=None,
                date=exemption_status.get("ruling_date"),
                summary=exemption_status.get("deductibility_status", "Unknown - not reported by the source"),
            )
        )

    filing = state.get("selected_filing")
    if filing:
        catalog.append(
            EvidenceReference(
                evidence_id="FILING-001",
                evidence_type="filing",
                title=f"Form {filing.get('form_type', 'unknown')} ({filing.get('filing_year', 'unknown')})",
                source="ProPublica Nonprofit Explorer",
                source_url=filing.get("document_url"),
                date=filing.get("tax_period"),
                summary=f"Freshness: {filing.get('freshness_status', 'unknown')}",
            )
        )

    if state.get("financial_evidence") or state.get("financial_metrics"):
        catalog.append(
            EvidenceReference(
                evidence_id="FIN-001",
                evidence_type="financial_metric",
                title="Financial evidence and calculated metrics",
                source="Form 990 filing (deterministic extraction/calculation)",
                source_url=filing.get("document_url") if filing else None,
                date=filing.get("tax_period") if filing else None,
                summary=f"Metrics status: {state.get('financial_metrics_status', 'unavailable')}",
            )
        )

    for index, item in enumerate(state.get("news_evidence", []), start=1):
        article = item.get("article") or {}
        catalog.append(
            EvidenceReference(
                evidence_id=f"NEWS-{index:03d}",
                evidence_type="news",
                title=article.get("title") or "Untitled article",
                source=article.get("publisher") or "Unknown publisher",
                source_url=article.get("url"),
                date=article.get("published_at"),
                summary=f"{item.get('claim_type', 'other')} / {item.get('evidence_status', 'unknown')}",
            )
        )

    critic_assessment = state.get("critic_assessment")
    if critic_assessment:
        catalog.append(
            EvidenceReference(
                evidence_id="CRITIC-001",
                evidence_type="critic_assessment",
                title="AURA Evidence Critic assessment",
                source="AURA Evidence Critic (Claude)",
                source_url=None,
                date=critic_assessment.get("generated_at"),
                summary=f"evidence_status: {critic_assessment.get('evidence_status', 'unknown')}",
            )
        )

    for index, action in enumerate(state.get("investigation_history", []), start=1):
        catalog.append(
            EvidenceReference(
                evidence_id=f"INVESTIGATION-{index:03d}",
                evidence_type="investigation_action",
                title=f"Investigation action: {action.get('action_type', 'unknown')}",
                source="AURA self-correction loop",
                source_url=None,
                date=action.get("executed_at"),
                summary=action.get("result_summary", ""),
            )
        )

    # Phase 11: MCP-backed source verifications - only ever populated
    # when the verify_source_authenticity action actually ran (which
    # itself only ever runs when AURA_MCP_ENABLED=true). Never a second
    # evidence system - these entries flow through the exact same
    # catalog every other evidence type uses.
    for index, verification in enumerate(state.get("mcp_source_verifications", []), start=1):
        catalog.append(
            EvidenceReference(
                evidence_id=f"MCP-{index:03d}",
                evidence_type="source_verification",
                title=f"Source verification: {verification.get('domain', 'unknown domain')}",
                source=verification.get("mcp_server") or "AURA MCP tool integration",
                source_url=verification.get("url"),
                date=verification.get("checked_at"),
                summary=verification.get("reason", ""),
            )
        )

    return catalog
