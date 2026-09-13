"""Client for the real ProPublica Nonprofit Explorer API.

Public API - no API key required, so there are no credentials to protect
here. All HTTP details (base URL, timeouts, error mapping, response
normalization) are isolated in this module so agents never touch raw HTTP.

API reference (verified, not invented):
  https://projects.propublica.org/nonprofits/api
  Base URL: https://projects.propublica.org/nonprofits/api/v2
  GET /search.json?q=...&state[id]=...&page=...
  GET /organizations/{ein}.json   (ein as digits, no dashes, in the path)
"""
import re
from typing import Optional

import httpx

from app.core.errors import (
    CharityLookupConnectionError,
    CharityLookupResponseError,
    CharityLookupTimeoutError,
)
from app.core.logging import get_logger
from app.schemas.charity import OrganizationCandidate

logger = get_logger("services.propublica")

BASE_URL = "https://projects.propublica.org/nonprofits/api/v2"

# IRS 501(c) subsection code -> display classification. Only subsections
# ProPublica commonly returns for charities are mapped; anything else is
# rendered generically rather than guessed.
_SUBSECTION_DISPLAY = {n: f"501(c)({n})" for n in range(1, 28)}


def _digits_only(value: str) -> str:
    return re.sub(r"\D", "", value)


def _normalize_organization(raw: dict) -> Optional[OrganizationCandidate]:
    """Convert one raw ProPublica organization object into our schema.

    Returns None if the raw object is missing the fields required to
    identify an organization at all (ein, name) - such a record cannot be
    used and is silently dropped rather than fabricated.
    """
    ein_raw = raw.get("strein") or raw.get("ein")
    name = raw.get("name")
    if not ein_raw or not name:
        return None

    digits = _digits_only(str(ein_raw))
    if len(digits) != 9:
        return None
    ein = f"{digits[:2]}-{digits[2:]}"

    subseccd = raw.get("subseccd")
    classification = _SUBSECTION_DISPLAY.get(subseccd) if subseccd else None

    ein_path = digits
    profile_url = raw.get("guidestar_url") or f"https://projects.propublica.org/nonprofits/organizations/{ein_path}"

    return OrganizationCandidate(
        ein=ein,
        name=name,
        sub_name=raw.get("sub_name") or None,
        city=raw.get("city") or None,
        state=raw.get("state") or None,
        address=raw.get("address") or None,
        zipcode=raw.get("zipcode") or None,
        subsection_code=subseccd,
        classification=classification,
        ntee_code=raw.get("ntee_code") or None,
        profile_url=profile_url,
    )


class ProPublicaClient:
    """Thin, testable wrapper around the ProPublica Nonprofit Explorer API."""

    def __init__(self, timeout: float = 10.0, client: Optional[httpx.Client] = None):
        self._timeout = timeout
        self._client = client or httpx.Client(base_url=BASE_URL, timeout=timeout)

    def search_organizations(
        self, query: str, *, state: Optional[str] = None, page: int = 0
    ) -> list[OrganizationCandidate]:
        """Search by keyword (organization name), optionally filtered by state."""
        params: dict = {"q": query, "page": page}
        if state:
            params["state[id]"] = state

        logger.info("ProPublica search: page=%s state=%s", page, state or "any")
        try:
            response = self._client.get("/search.json", params=params)
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            logger.error("ProPublica search timed out")
            raise CharityLookupTimeoutError(log_detail=str(exc)) from exc
        except httpx.HTTPStatusError as exc:
            logger.error("ProPublica search HTTP error status=%s", exc.response.status_code)
            raise CharityLookupResponseError(
                user_message="Charity registry returned an unexpected response. Please try again.",
                log_detail=str(exc),
            ) from exc
        except httpx.RequestError as exc:
            logger.error("ProPublica search connection error")
            raise CharityLookupConnectionError(log_detail=str(exc)) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            logger.error("ProPublica search returned malformed JSON")
            raise CharityLookupResponseError(log_detail=str(exc)) from exc

        organizations = payload.get("organizations")
        if not isinstance(organizations, list):
            logger.error("ProPublica search response missing 'organizations' list")
            raise CharityLookupResponseError(
                log_detail="'organizations' field missing or not a list"
            )

        candidates = [
            candidate
            for raw in organizations
            if (candidate := _normalize_organization(raw)) is not None
        ]
        logger.info("ProPublica search returned %d usable candidate(s)", len(candidates))
        return candidates

    def get_organization(self, ein: str) -> Optional[OrganizationCandidate]:
        """Look up a single organization by exact EIN. Returns None if not found."""
        digits = _digits_only(ein)
        if len(digits) != 9:
            raise CharityLookupResponseError(
                user_message="Please provide a valid charity name or EIN.",
                log_detail=f"invalid EIN length for lookup: {len(digits)}",
            )

        logger.info("ProPublica EIN lookup")
        try:
            response = self._client.get(f"/organizations/{digits}.json")
            if response.status_code == 404:
                logger.info("ProPublica EIN lookup: not found")
                return None
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            logger.error("ProPublica EIN lookup timed out")
            raise CharityLookupTimeoutError(log_detail=str(exc)) from exc
        except httpx.HTTPStatusError as exc:
            logger.error("ProPublica EIN lookup HTTP error status=%s", exc.response.status_code)
            raise CharityLookupResponseError(log_detail=str(exc)) from exc
        except httpx.RequestError as exc:
            logger.error("ProPublica EIN lookup connection error")
            raise CharityLookupConnectionError(log_detail=str(exc)) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            logger.error("ProPublica EIN lookup returned malformed JSON")
            raise CharityLookupResponseError(log_detail=str(exc)) from exc

        org_raw = payload.get("organization")
        if not isinstance(org_raw, dict):
            logger.error("ProPublica EIN lookup response missing 'organization' object")
            raise CharityLookupResponseError(
                log_detail="'organization' field missing or not an object"
            )

        candidate = _normalize_organization(org_raw)
        if candidate is None:
            logger.error("ProPublica EIN lookup returned an unusable organization record")
            raise CharityLookupResponseError(
                log_detail="organization record missing ein/name"
            )
        return candidate

    def close(self) -> None:
        self._client.close()
