"""Pydantic schemas for Phase 6: Evidence Critic Agent.

The Critic evaluates whether the evidence assembled by Phases 2-5 is
sufficient, fresh, consistent, and well-sourced enough for a later phase
to act on - it never produces a donation recommendation, a risk score, or
a "safe/unsafe" judgment. `CriticEvidencePacket` is the compact,
Claude-facing input; `CriticAssessment` is Claude's structured output,
validated against this schema before being trusted at all.
"""
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

EvidenceStatus = Literal[
    "sufficient", "needs_more_evidence", "conflicting_evidence", "insufficient_evidence"
]
ConfidenceLevel = Literal["high", "medium", "low"]
CompletenessLevel = Literal["complete", "mostly_complete", "partial", "insufficient"]
SourceQualityLevel = Literal["strong", "mixed", "weak", "unknown"]
FreshnessAssessment = Literal["current", "moderate", "stale", "unknown"]
IdentityConsistency = Literal["strong", "probable", "uncertain", "weak"]
CriticStatus = Literal["completed", "unavailable"]


class CriticEvidencePacket(BaseModel):
    """Compact, Claude-facing summary of everything Phases 2-5 assembled.

    Deliberately not a raw dump of LangGraph state - only fields the
    Critic actually needs, to keep token usage bounded and to avoid
    exposing anything beyond the evidence itself (no config, no secrets).
    """

    organization: Optional[dict[str, Any]] = None
    filing: Optional[dict[str, Any]] = None
    financial_evidence: Optional[dict[str, Any]] = None
    financial_metrics: Optional[dict[str, Any]] = None
    news_investigation: Optional[dict[str, Any]] = None
    news_evidence: list[dict[str, Any]] = Field(default_factory=list)
    # Phase 11: MCP-backed source verifications (see
    # app/services/investigation_actions.py::_verify_source_authenticity).
    # Supplementary provenance signals only - never proof of legitimacy on
    # their own; see the Critic's system prompt rule 8.
    source_verifications: list[dict[str, Any]] = Field(default_factory=list)


class CriticFinding(BaseModel):
    """One finding, optionally pointing back at the evidence that supports it."""

    summary: str
    evidence_ref: Optional[str] = None


class CriticAssessment(BaseModel):
    """Claude's structured evaluation of the assembled evidence.

    Contains no donation recommendation, risk score, or grade - by
    construction, this schema has no field capable of expressing one.
    """

    evidence_status: EvidenceStatus
    confidence: ConfidenceLevel
    evidence_completeness: CompletenessLevel
    source_quality: SourceQualityLevel
    freshness_assessment: FreshnessAssessment
    identity_consistency: IdentityConsistency
    conflicting_evidence: list[str] = Field(default_factory=list)
    key_findings: list[CriticFinding] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    reasoning_summary: str
    recommended_next_investigation: list[str] = Field(default_factory=list)
    model: Optional[str] = None
    generated_at: Optional[str] = None


class EvidenceAssessmentResponse(BaseModel):
    """Response body for POST .../{ein}/evidence-assessment."""

    ein: str
    organization_name: Optional[str] = None
    critic_status: CriticStatus
    assessment: Optional[CriticAssessment] = None
    errors: list[str] = Field(default_factory=list)
