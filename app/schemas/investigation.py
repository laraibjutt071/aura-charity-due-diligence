"""Pydantic schemas for Phase 7: Agentic Investigation & Self-Correction Loop.

Claude (via the Phase 6 Critic) may suggest that more evidence is needed
and what kind - but every schema in this file is built so that the actual
decision of *whether* and *how* to act is made by deterministic Python
reading structured fields, never by executing free text. `InvestigationAction`
is only ever constructed by `app/services/investigation_planner.py` from a
closed set of `InvestigationActionType` values - there is no field an LLM
could fill in that would expand what AURA is capable of doing.
"""
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

InvestigationActionType = Literal[
    "fetch_additional_filing",
    "search_recent_news",
    "broaden_news_search",
    "verify_identity_context",
    "verify_source_authenticity",  # Phase 11: MCP-backed, added without removing any prior action
    "verify_profile_authenticity",  # MCP-backed, verifies selected_organization.profile_url instead of a filing document
    "stop",
]

InvestigationActionStatus = Literal[
    "executed", "skipped", "failed", "no_new_evidence", "blocked"
]

RetryStatus = Literal[
    "not_started",
    "action_selected",
    "executing",
    "completed",
    "no_new_evidence",
    "max_retries_reached",
    "stopped",
    "failed",
]


class InvestigationAction(BaseModel):
    """One deterministically-selected, allowlisted action to execute next."""

    action_type: InvestigationActionType
    reason: str
    target: Optional[str] = None
    priority: int = 0
    source: Literal["critic_recommendation", "deterministic_fallback"] = "deterministic_fallback"
    parameters: dict[str, Any] = Field(default_factory=dict)


class InvestigationActionResult(BaseModel):
    """The verified outcome of executing one InvestigationAction.

    `status` distinguishes "the tool call succeeded but found nothing new"
    (`no_new_evidence`) from genuine success (`executed`) and from a
    real failure (`failed`) - these must never be conflated.
    """

    action_type: InvestigationActionType
    attempt: int
    status: InvestigationActionStatus
    reason: str
    evidence_count_before: int = 0
    evidence_count_after: int = 0
    evidence_added: int = 0
    result_summary: str
    error: Optional[str] = None
    executed_at: str


class InvestigationLoopSummary(BaseModel):
    """Response body for POST .../{ein}/investigate."""

    ein: str
    organization_name: Optional[str] = None
    critic_status: Optional[str] = None
    critic_assessment: Optional[dict[str, Any]] = None
    retry_count: int = 0
    max_retries: int = 0
    retry_status: RetryStatus = "not_started"
    retry_reason: Optional[str] = None
    investigation_history: list[InvestigationActionResult] = Field(default_factory=list)
    investigation_complete: bool = False
