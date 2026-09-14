"""Pydantic schemas for Phase 8: Final Verdict & Explainability.

Three concepts stay deliberately distinct throughout this file:

  A. Evidence - what the external sources actually report (Phases 2-5).
  B. Evidence assessment - whether that evidence is sufficient, fresh,
     consistent, and reliable (Phase 6's `CriticAssessment`).
  C. Final due-diligence assessment (`FinalVerdict`, this file) - a
     structured conclusion synthesized from A and B, together with their
     limitations.

`FinalVerdict.confidence` means "confidence that THIS ASSESSMENT is
well-supported by the evidence" - never "probability the charity is
good." There is no field anywhere in this schema that could express a
numeric risk/trust/safety/donation score; `verdict` is a closed 4-value
enum and every reason/concern/indicator must cite an `evidence_id` from
a Python-generated `EvidenceReference` catalog (see
app/services/evidence_catalog.py) - Claude cites evidence, it does not
invent it.
"""
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

FinalVerdictCategory = Literal[
    "favorable", "caution", "significant_concerns", "insufficient_evidence"
]
VerdictConfidence = Literal["high", "medium", "low"]
EvidenceReferenceType = Literal[
    "organization", "filing", "financial_metric", "news", "critic_assessment", "investigation_action",
    "source_verification",  # Phase 11: MCP-backed source/domain verification
    "tax_exemption_status",  # IRS EO BMF deductibility/foundation/exemption status (deepened ProPublica usage)
]
FinalAssessmentStatus = Literal["completed", "unavailable"]


class EvidenceReference(BaseModel):
    """One deterministically Python-generated evidence citation.

    Claude may only *cite* an existing `evidence_id` from the catalog it
    is given inside `FinalEvidencePacket.evidence_catalog` - it never
    generates its own IDs, source names, URLs, or dates for these.
    """

    evidence_id: str
    evidence_type: EvidenceReferenceType
    title: str
    source: str
    source_url: Optional[str] = None
    date: Optional[str] = None
    summary: str = ""


class VerdictReason(BaseModel):
    """One reason, concern, or positive indicator - always evidence-linked.

    `evidence_refs` must name only `evidence_id` values that actually
    appear in the supplied catalog; an unknown reference discards the
    whole assessment (see app/services/final_assessment.py).
    """

    text: str
    evidence_refs: list[str] = Field(default_factory=list)


class FinalVerdict(BaseModel):
    """Claude's structured final due-diligence assessment.

    Schema-validated and evidence-reference-validated before being
    trusted at all (mirrors Phase 6's two-layer trust model). Contains no
    donation amount, no numeric risk/trust/safety score, and no field
    that could express "guaranteed safe" or "definitely donate" - `verdict`
    is documented as a bounded, explicitly-scoped category, never an
    absolute guarantee.

    `model` and `generated_at` are always overwritten by
    `generate_final_assessment()` after validation, never trusted from
    Claude's own output (provenance is Python-stamped, not model-claimed).
    `investigated_sources` and `investigation_attempts` are likewise
    deterministically stamped by Python from the evidence packet, not
    trusted from Claude's guess.
    """

    verdict: FinalVerdictCategory
    confidence: VerdictConfidence
    summary: str
    key_reasons: list[VerdictReason] = Field(default_factory=list)
    positive_indicators: list[VerdictReason] = Field(default_factory=list)
    concerns: list[VerdictReason] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    evidence_coverage: str = ""
    investigated_sources: list[str] = Field(default_factory=list)
    investigation_attempts: int = 0
    model: Optional[str] = None
    generated_at: Optional[str] = None


class FinalEvidencePacket(BaseModel):
    """Compact, Claude-facing summary of the final Phase 2-7 evidence state.

    Deliberately not a raw LangGraph state dump - trimmed exactly like
    Phase 6's `CriticEvidencePacket`, plus the Phase 7 investigation
    history/retry outcome and the Phase 8 evidence catalog Claude must
    cite by ID. `critic_assessment` is `None` whenever the Critic never
    completed - callers must never ask Claude to pretend one exists.
    """

    organization: Optional[dict[str, Any]] = None
    filing: Optional[dict[str, Any]] = None
    financial_evidence: Optional[dict[str, Any]] = None
    financial_metrics: Optional[dict[str, Any]] = None
    news_investigation: Optional[dict[str, Any]] = None
    news_evidence: list[dict[str, Any]] = Field(default_factory=list)
    critic_assessment: Optional[dict[str, Any]] = None
    investigation_history: list[dict[str, Any]] = Field(default_factory=list)
    retry_status: Optional[str] = None
    retry_reason: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 0
    evidence_catalog: list[EvidenceReference] = Field(default_factory=list)


class FinalAssessmentResponse(BaseModel):
    """Response body for POST .../{ein}/final-assessment."""

    ein: str
    organization_name: Optional[str] = None
    final_assessment_status: FinalAssessmentStatus
    verdict: Optional[FinalVerdict] = None
    evidence_catalog: list[EvidenceReference] = Field(default_factory=list)
    investigation_history: list[dict[str, Any]] = Field(default_factory=list)
    retry_status: Optional[str] = None
    retry_reason: Optional[str] = None
    errors: list[str] = Field(default_factory=list)
