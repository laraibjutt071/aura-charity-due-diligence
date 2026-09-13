"""Deterministic identity resolution for Phase 2.

Given a CharitySearchQuery and a list of candidate organizations returned
by ProPublica, decide whether AURA can confidently verify a single
organization, whether the result is genuinely ambiguous, or whether
nothing usable was found.

Matching is entirely rule-based (EIN equality, normalized name similarity,
state agreement) so every confidence score is explainable and reproducible
- no LLM is asked to invent a confidence value. This is a deliberate
Phase 2 scope decision: semantic (LLM-assisted) disambiguation is left for
a later phase, since a wrong deterministic "not found" is always safer
than a fabricated verification.
"""
import difflib
import re
from dataclasses import dataclass

from app.schemas.charity import (
    CharitySearchQuery,
    IdentityCandidate,
    IdentityResolutionResult,
    OrganizationCandidate,
)

# Score thresholds -> confidence category. Kept as named constants so the
# reasoning is auditable rather than magic numbers scattered in logic.
HIGH_THRESHOLD = 0.90
MEDIUM_THRESHOLD = 0.60
STATE_MATCH_BONUS = 0.05
AMBIGUITY_GAP = 0.15  # min score gap required for a HIGH top match to stand alone

# A short/partial query name (e.g. "Red Cross") whose every word appears in
# a candidate's name is a real signal of relevance, but on its own it is
# never enough to auto-verify - only enough to earn a MEDIUM-tier look, so
# multiple such candidates correctly surface as ambiguous rather than one
# being silently picked.
CONTAINMENT_SCORE = 0.70

_PUNCTUATION_RE = re.compile(r"[^a-z0-9\s]")
_WHITESPACE_RE = re.compile(r"\s+")
_LEADING_THE_RE = re.compile(r"^the\s+")
_STOPWORDS = {"the", "of", "and", "a", "an"}


def _normalize_name(name: str) -> str:
    cleaned = name.lower()
    cleaned = _PUNCTUATION_RE.sub(" ", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    cleaned = _LEADING_THE_RE.sub("", cleaned)
    return cleaned


def _tokens(name: str) -> set[str]:
    return {w for w in _normalize_name(name).split() if w not in _STOPWORDS and len(w) > 1}


def _containment(query_name: str, candidate_name: str) -> float:
    """Fraction of query_name's significant words found in candidate_name."""
    query_tokens = _tokens(query_name)
    if not query_tokens:
        return 0.0
    candidate_tokens = _tokens(candidate_name)
    return len(query_tokens & candidate_tokens) / len(query_tokens)


def _name_similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _normalize_name(a), _normalize_name(b)).ratio()


def _category(score: float) -> str:
    if score >= HIGH_THRESHOLD:
        return "HIGH"
    if score >= MEDIUM_THRESHOLD:
        return "MEDIUM"
    return "LOW"


@dataclass
class _Scored:
    candidate: OrganizationCandidate
    score: float
    reasons: list[str]


def _score_by_ein(query_ein: str, candidates: list[OrganizationCandidate]) -> list[_Scored]:
    scored = []
    for candidate in candidates:
        if candidate.ein == query_ein:
            scored.append(_Scored(candidate=candidate, score=1.0, reasons=["Exact EIN match"]))
    return scored


def _score_by_name(
    query: CharitySearchQuery, candidates: list[OrganizationCandidate]
) -> list[_Scored]:
    scored = []
    query_name = query.charity_name or ""
    for candidate in candidates:
        reasons: list[str] = []
        similarity = _name_similarity(candidate.name, query_name)
        sub_name_similarity = (
            _name_similarity(candidate.sub_name, query_name) if candidate.sub_name else 0.0
        )
        best_similarity = max(similarity, sub_name_similarity)

        containment = max(
            _containment(query_name, candidate.name),
            _containment(query_name, candidate.sub_name) if candidate.sub_name else 0.0,
        )

        if best_similarity >= 0.999:
            reasons.append("Exact name match")
        elif best_similarity >= HIGH_THRESHOLD:
            reasons.append("Strong name match")
        elif best_similarity >= MEDIUM_THRESHOLD:
            reasons.append("Partial name match")

        score = best_similarity
        if containment >= 0.999 and score < CONTAINMENT_SCORE:
            score = CONTAINMENT_SCORE
            reasons.append("Charity name contains all query terms")
        if query.state and candidate.state and query.state == candidate.state:
            score = min(1.0, score + STATE_MATCH_BONUS)
            reasons.append("State matches")
        elif query.state and candidate.state and query.state != candidate.state:
            reasons.append("State does not match")

        if candidate.classification:
            reasons.append(f"Registered as {candidate.classification} in the IRS registry")

        scored.append(_Scored(candidate=candidate, score=score, reasons=reasons))
    return scored


def resolve_identity(
    query: CharitySearchQuery, candidates: list[OrganizationCandidate]
) -> IdentityResolutionResult:
    """Resolve a search query against candidate organizations.

    Resolution order (most to least precise):
      1. Exact EIN match - always decisive when the query specifies an EIN.
      2. Name (+ optional state) similarity scoring for everything else.
    """
    if not candidates:
        return IdentityResolutionResult(status="not_found")

    if query.ein:
        scored = _score_by_ein(query.ein, candidates)
        if not scored:
            return IdentityResolutionResult(status="not_found")
        # An EIN identifies at most one real organization.
        top = scored[0]
        return IdentityResolutionResult(
            status="verified",
            organization=top.candidate,
            confidence="HIGH",
            reasons=top.reasons,
            candidates=[
                IdentityCandidate(
                    organization=top.candidate, confidence="HIGH", score=top.score, reasons=top.reasons
                )
            ],
        )

    if not query.charity_name:
        # No EIN and no name to match against - nothing to resolve.
        return IdentityResolutionResult(status="not_found")

    scored = _score_by_name(query, candidates)
    scored.sort(key=lambda s: s.score, reverse=True)

    identity_candidates = [
        IdentityCandidate(
            organization=s.candidate, confidence=_category(s.score), score=s.score, reasons=s.reasons
        )
        for s in scored
    ]

    top = scored[0]
    top_category = _category(top.score)

    if top_category == "LOW":
        return IdentityResolutionResult(status="not_found")

    second_score = scored[1].score if len(scored) > 1 else 0.0
    is_clear_winner = (top.score - second_score) >= AMBIGUITY_GAP

    if top_category == "HIGH" and is_clear_winner:
        return IdentityResolutionResult(
            status="verified",
            organization=top.candidate,
            confidence="HIGH",
            reasons=top.reasons,
            candidates=[identity_candidates[0]],
        )

    # Multiple candidates are plausible (HIGH tie, or best is only MEDIUM) -
    # never silently guess; surface the options for the caller/UI to resolve.
    plausible = [ic for ic in identity_candidates if ic.confidence in ("HIGH", "MEDIUM")]
    return IdentityResolutionResult(
        status="ambiguous",
        candidates=plausible[:5],
    )
