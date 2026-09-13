"""Pydantic schemas for Phase 3: Form 990 Filing Intelligence.

These model exactly what ProPublica's Nonprofit Explorer API actually
returns for an organization's filings (verified against live API
responses before writing this file - not assumed from memory). Nothing
here computes a ratio, score, or judgment; Phase 3 hands Phase 4 raw,
traceable facts only.
"""
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

FormType = Literal["990", "990-EZ", "990-PF", "unknown"]
FreshnessStatus = Literal["recent", "aging", "outdated", "unknown"]
FilingSelectionStatus = Literal[
    "selected", "no_filing", "unusable_filing", "unsupported_form", "insufficient_evidence"
]


class FilingRecord(BaseModel):
    """One Form 990-family filing as reported by the source registry.

    `available` distinguishes a filing ProPublica has extracted structured
    financial data for (`filings_with_data`) from one it only has bare
    metadata for (`filings_without_data`, e.g. a very recent filing not
    yet processed) - only the former can produce FinancialEvidence.
    """

    filing_id: str
    ein: str
    tax_period: Optional[str] = None
    filing_year: Optional[int] = None
    form_type: FormType = "unknown"
    form_type_code: Optional[int] = None
    filing_date: Optional[str] = None
    source: str = "ProPublica Nonprofit Explorer"
    source_url: Optional[str] = None
    document_url: Optional[str] = None
    available: bool = False
    freshness_status: FreshnessStatus = "unknown"
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class FinancialEvidence(BaseModel):
    """Deterministically extracted, source-traceable financial facts.

    A field is `None` whenever the source filing does not report it -
    never a guessed or defaulted 0. `fields_missing` names every field
    Phase 3 attempted to extract but could not, and `notes` explains why
    (e.g. a field genuinely does not exist on a 990-EZ). No ratios, health
    scores, or judgments are computed here - that is Phase 4.
    """

    filing_id: str
    ein: str
    tax_year: Optional[int] = None
    form_type: FormType = "unknown"

    total_revenue: Optional[int] = None
    total_expenses: Optional[int] = None
    program_service_expenses: Optional[int] = None
    management_general_expenses: Optional[int] = None
    fundraising_expenses: Optional[int] = None
    total_assets: Optional[int] = None
    total_liabilities: Optional[int] = None
    net_assets: Optional[int] = None
    contributions: Optional[int] = None
    grants_received: Optional[int] = None
    grants_paid: Optional[int] = None
    salaries_compensation: Optional[int] = None

    source: str = "ProPublica Nonprofit Explorer"
    source_url: Optional[str] = None
    extraction_method: Literal["structured_filing"] = "structured_filing"
    fields_available: list[str] = Field(default_factory=list)
    fields_missing: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class FilingSelectionResult(BaseModel):
    """Outcome of deterministically choosing which filing to use as evidence."""

    status: FilingSelectionStatus
    selected_filing: Optional[FilingRecord] = None
    available_filings: list[FilingRecord] = Field(default_factory=list)
    selection_reason: str


class FilingInvestigationResponse(BaseModel):
    """Response body for GET/POST .../{ein}/filings."""

    ein: str
    organization_name: Optional[str] = None
    filing_status: FilingSelectionStatus
    selection_reason: str
    selected_filing: Optional[FilingRecord] = None
    financial_evidence: Optional[FinancialEvidence] = None
    available_filings: list[FilingRecord] = Field(default_factory=list)
