"""Pydantic schemas for Phase 5: Recent News & External Evidence Investigation.

`NewsArticle` models exactly what NewsAPI.org's `/v2/everything` endpoint
returns (verified against live API documentation before writing this
file). `NewsEvidence` is a deliberately separate model layered on top of
an article: an article is a fact ("this was published"), evidence is
AURA's classification of it (claim type, and - critically - whether the
underlying source reports an allegation, an official finding, or a plain
event). AURA never upgrades "accused of X" into "committed X" - see
`evidence_status`.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field

ClaimType = Literal[
    "lawsuit",
    "regulatory_action",
    "investigation",
    "fraud_allegation",
    "financial_misconduct",
    "executive_misconduct",
    "governance_issue",
    "fundraising_issue",
    "financial_issue",
    "operational_issue",
    "scandal",
    "positive_development",
    "award",
    "program_development",
    "other",
]

EvidenceStatus = Literal[
    "reported_allegation",
    "reported_event",
    "official_action",
    "court_ruling",
    "regulatory_finding",
    "organizational_statement",
    "unknown",
]

MatchStatus = Literal["strong_match", "probable_match", "weak_match", "unrelated"]

FreshnessCategory = Literal["very_recent", "recent", "older", "unknown"]

NewsInvestigationStatus = Literal["completed", "no_results", "partial", "failed"]


class NewsArticle(BaseModel):
    """One article exactly as reported by the news source - a fact, not a judgment."""

    title: str
    description: Optional[str] = None
    publisher: Optional[str] = None
    author: Optional[str] = None
    published_at: Optional[str] = None
    url: str
    image_url: Optional[str] = None
    api_source: str = "NewsAPI.org"
    retrieved_at: str
    search_query: str
    article_id: Optional[str] = None


class NewsEvidence(BaseModel):
    """AURA's classification of one article, derived from - not replacing - it.

    `evidence_status` preserves the source's own epistemic status: an
    article reporting an accusation stays `reported_allegation` forever,
    never silently becoming a confirmed fact.
    """

    article: NewsArticle
    claim_type: ClaimType
    evidence_status: EvidenceStatus
    match_status: MatchStatus
    match_reasons: list[str] = Field(default_factory=list)
    supporting_text: Optional[str] = None
    source: str
    source_url: str
    published_at: Optional[str] = None
    freshness: FreshnessCategory = "unknown"
    age_days: Optional[int] = None
    evidence_notes: list[str] = Field(default_factory=list)


class SearchWindow(BaseModel):
    from_date: str
    to_date: str
    lookback_days: int


class NewsInvestigationResult(BaseModel):
    """Metadata and outcome of one news investigation run.

    `no_results` and `failed` are never conflated: the former means the
    search completed and found nothing relevant; the latter means the
    search itself could not be completed. Neither implies anything about
    whether controversy exists.
    """

    organization_name: Optional[str] = None
    ein: Optional[str] = None
    searched_at: str
    search_window: SearchWindow
    query_used: str
    provider: str = "NewsAPI.org"
    articles_found: int = 0
    articles_relevant: int = 0
    status: NewsInvestigationStatus
    errors: list[str] = Field(default_factory=list)


class NewsInvestigationResponse(BaseModel):
    """Response body for POST .../{ein}/news."""

    ein: str
    organization_name: Optional[str] = None
    status: NewsInvestigationStatus
    search_window: SearchWindow
    query_used: str
    provider: str = "NewsAPI.org"
    articles_found: int = 0
    articles_relevant: int = 0
    evidence: list[NewsEvidence] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
