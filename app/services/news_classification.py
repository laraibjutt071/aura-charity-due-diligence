"""Deterministic claim-type and evidence-status classification for Phase 5.

Entirely keyword-based - no LLM, no invented interpretation. This is a
best-effort, transparent heuristic over the article's own title and
description text, not a legal or authoritative determination; Phase 6
owns deeper evidence evaluation.

The single most important rule in this module: `evidence_status` must
never promote an allegation to a confirmed fact. "Accused of financial
misconduct" classifies as claim_type=financial_misconduct AND
evidence_status=reported_allegation - never evidence_status=confirmed_*
(no such status exists in the schema at all, by design).
"""
from app.schemas.news import ClaimType, EvidenceStatus

# Checked in order; the first matching claim type wins. Order matters:
# more specific negative categories are checked before generic ones.
_CLAIM_KEYWORDS: list[tuple[ClaimType, list[str]]] = [
    ("lawsuit", ["lawsuit", "sued", "sues ", "files suit", "class action"]),
    ("regulatory_action", ["attorney general", "regulator", "revoked", "suspended its license", "sec charges", "ftc "]),
    ("investigation", ["investigation", "investigating", "under scrutiny", "probe"]),
    ("fraud_allegation", ["fraud", "embezzle"]),
    ("financial_misconduct", ["misappropriat", "financial misconduct", "misused funds", "misuse of funds"]),
    ("executive_misconduct", ["ceo resign", "executive resign", "ousted", "steps down amid", "resigned amid"]),
    ("governance_issue", ["board resign", "governance concern", "conflict of interest"]),
    ("fundraising_issue", ["fundraising scandal", "donor complaint", "solicitation complaint"]),
    ("scandal", ["scandal"]),
    ("award", ["award", "honored", "recognized for", "recognised for"]),
    ("program_development", ["launches", "expands", "new partnership", "opens new", "unveils"]),
    ("positive_development", ["milestone", "record donations", "surpasses its goal", "surpasses goal"]),
]

_ALLEGATION_MARKERS = ["accused of", "alleged", "allegedly", "accusation", "claims that", "lawsuit alleges"]
_COURT_MARKERS = ["court ruled", "judge ruled", "found guilty", "convicted", "verdict"]
_REGULATORY_MARKERS = ["attorney general", "sec charges", "ftc ", "regulator fined", "revoked its", "suspended its license"]
_STATEMENT_MARKERS = ["said in a statement", "spokesperson said", "announced that it", "said in a written statement"]

_POSITIVE_CLAIM_TYPES = {"award", "program_development", "positive_development"}


def classify_claim(text: str) -> ClaimType:
    """Determine what an article's headline/description is substantively about."""
    lowered = text.lower()
    for claim_type, keywords in _CLAIM_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return claim_type
    return "other"


def classify_evidence_status(text: str, claim_type: ClaimType) -> EvidenceStatus:
    """Determine the epistemic status of the claim - allegation vs. finding vs. plain report.

    Checked in order of authority: a court ruling or regulatory finding
    outranks allegation language that might also appear in the same
    article (e.g. "the lawsuit alleging fraud was resolved when a judge
    ruled..."). Allegation language is checked before any generic
    "reported_event" fallback, since it is the most safety-critical
    distinction in this module.
    """
    lowered = text.lower()

    if any(marker in lowered for marker in _COURT_MARKERS):
        return "court_ruling"
    if any(marker in lowered for marker in _REGULATORY_MARKERS):
        return "regulatory_finding"
    if any(marker in lowered for marker in _ALLEGATION_MARKERS):
        return "reported_allegation"
    if any(marker in lowered for marker in _STATEMENT_MARKERS):
        return "organizational_statement"
    if claim_type in _POSITIVE_CLAIM_TYPES:
        return "reported_event"
    if claim_type == "other":
        return "unknown"
    return "reported_event"
