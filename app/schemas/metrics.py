"""Pydantic schemas for Phase 4: Financial Health Engine.

Every metric here is a deterministic arithmetic function of Phase 3's
FinancialEvidence - no LLM involvement, no invented formulas, and no
health/quality judgment. A metric whose required input field(s) are
missing from the source filing (per Phase 3's verified findings, this is
routine for the program/management/fundraising breakdown - ProPublica's
structured API simply doesn't expose it) reports `calculation_status:
"not_calculable"` with a stated reason, never a fabricated value or a
silent 0.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.filing import FilingSelectionStatus, FinancialEvidence, FreshnessStatus

MetricUnit = Literal["percent", "ratio", "usd"]
CalculationStatus = Literal["calculated", "not_calculable"]
MetricsStatus = Literal["calculated", "partial", "unavailable"]


class FinancialMetric(BaseModel):
    """One deterministically computed (or explicitly non-computable) metric."""

    metric: str
    label: str
    value: Optional[float] = None
    unit: MetricUnit
    formula: str
    input_fields: list[str] = Field(default_factory=list)
    calculation_status: CalculationStatus
    calculation_reason: Optional[str] = None
    source: str = "Form 990 structured filing data"


class FinancialMetricsResult(BaseModel):
    """Every Phase 4 metric computed for one filing's financial evidence."""

    filing_id: str
    ein: str
    tax_year: Optional[int] = None
    filing_freshness: FreshnessStatus = "unknown"
    metrics: list[FinancialMetric] = Field(default_factory=list)
    metrics_status: MetricsStatus
    source: str = "Form 990 structured filing data"


class FinancialMetricsResponse(BaseModel):
    """Response body for POST .../{ein}/financial-metrics."""

    ein: str
    organization_name: Optional[str] = None
    filing_status: FilingSelectionStatus
    selection_reason: str
    financial_evidence: Optional[FinancialEvidence] = None
    financial_metrics: Optional[FinancialMetricsResult] = None
