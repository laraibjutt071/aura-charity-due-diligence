"""Pydantic schemas for Phase 2: Charity Identification & Verification.

These schemas are the contract between the intake agent, the ProPublica
client, identity resolution, the LangGraph state, and the FastAPI/Streamlit
surfaces. All fields reflect real data only - nothing here is ever
populated with fabricated/placeholder values.
"""
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.irs_status import IRSExemptionStatus

# USPS two-letter state/territory codes accepted by ProPublica's state[id] filter.
US_STATE_CODES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC", "PR", "GU", "VI", "AS", "MP",
}

_EIN_DIGITS_RE = re.compile(r"\D")


def normalize_ein(raw: str) -> str:
    """Normalize an EIN to the canonical XX-XXXXXXX form.

    Raises ValueError if the input does not contain exactly 9 digits.
    """
    digits = _EIN_DIGITS_RE.sub("", raw)
    if len(digits) != 9:
        raise ValueError(f"EIN must contain exactly 9 digits, got {len(digits)}")
    return f"{digits[:2]}-{digits[2:]}"


class CharitySearchQuery(BaseModel):
    """Structured search parameters extracted from a natural-language request."""

    charity_name: Optional[str] = Field(default=None, max_length=200)
    state: Optional[str] = Field(default=None)
    ein: Optional[str] = Field(default=None)
    original_query: str = Field(..., min_length=1, max_length=500)

    @field_validator("charity_name")
    @classmethod
    def validate_charity_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        return cleaned

    @field_validator("state")
    @classmethod
    def validate_state(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            return None
        if cleaned not in US_STATE_CODES:
            raise ValueError(f"'{cleaned}' is not a recognized US state/territory code")
        return cleaned

    @field_validator("ein")
    @classmethod
    def validate_ein(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        return normalize_ein(cleaned)

    @field_validator("original_query")
    @classmethod
    def validate_original_query(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("original_query must not be empty")
        return cleaned


class OrganizationCandidate(BaseModel):
    """A single nonprofit organization as returned by ProPublica, normalized.

    Only fields ProPublica actually returns are populated; anything missing
    from the source response is left as None rather than guessed.
    """

    ein: str
    name: str
    sub_name: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    address: Optional[str] = None
    zipcode: Optional[str] = None
    subsection_code: Optional[int] = None
    classification: Optional[str] = None
    ntee_code: Optional[str] = None
    profile_url: Optional[str] = None
    source: str = "ProPublica Nonprofit Explorer"
    # Populated only from a full `get_organization()` lookup (never from
    # a `search_organizations()` result, which ProPublica returns with a
    # lighter object) - see app/services/irs_exemption_status.py. `None`
    # means the source simply didn't report these codes, never that
    # contributions are or aren't deductible.
    exemption_status: Optional[IRSExemptionStatus] = None


class IdentityCandidate(BaseModel):
    """An organization candidate annotated with match confidence and reasons."""

    organization: OrganizationCandidate
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    score: float
    reasons: list[str] = Field(default_factory=list)


class IdentityResolutionResult(BaseModel):
    """Outcome of resolving a CharitySearchQuery against candidate organizations."""

    status: Literal["verified", "ambiguous", "not_found"]
    organization: Optional[OrganizationCandidate] = None
    confidence: Optional[Literal["HIGH", "MEDIUM", "LOW"]] = None
    reasons: list[str] = Field(default_factory=list)
    candidates: list[IdentityCandidate] = Field(default_factory=list)


class IdentifyRequest(BaseModel):
    """Request body for POST /api/v1/charities/identify."""

    query: str = Field(..., min_length=1, max_length=500)


class IdentifyResponse(BaseModel):
    """Response body for POST /api/v1/charities/identify."""

    status: Literal["verified", "ambiguous", "not_found"]
    organization: Optional[OrganizationCandidate] = None
    confidence: Optional[Literal["HIGH", "MEDIUM", "LOW"]] = None
    reasons: list[str] = Field(default_factory=list)
    candidates: list[IdentityCandidate] = Field(default_factory=list)
    source: str = "ProPublica Nonprofit Explorer"
