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
import datetime
import re
from typing import Optional

import httpx

from app.core.errors import (
    CharityLookupConnectionError,
    CharityLookupResponseError,
    CharityLookupTimeoutError,
    FilingAPIConnectionError,
    FilingAPIHTTPError,
    FilingAPITimeoutError,
    FilingIdentityMismatchError,
    FilingMalformedResponseError,
)
from app.core.logging import get_logger
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord
from app.services.irs_exemption_status import decode_exemption_status

logger = get_logger("services.propublica")

BASE_URL = "https://projects.propublica.org/nonprofits/api/v2"

# IRS 501(c) subsection code -> display classification. Only subsections
# ProPublica commonly returns for charities are mapped; anything else is
# rendered generically rather than guessed.
_SUBSECTION_DISPLAY = {n: f"501(c)({n})" for n in range(1, 28)}

# ProPublica's numeric `formtype` code -> real IRS form name. Verified
# against live API responses: 0 = Form 990, 1 = Form 990-EZ, 2 = Form 990-PF.
_FORM_TYPE_MAP = {0: "990", 1: "990-EZ", 2: "990-PF"}

# Filing age (in whole years) -> a purely factual freshness bucket. This is
# NOT a health judgment - Phase 3 never says a recent filing means the
# charity is "healthy" or "good"; it only reports the fact of how old the
# most current on-record filing is. A charity's Form 990 for fiscal year N
# is normally filed and processed within roughly a year of fiscal year end,
# so a 0-1 year gap is expected/"recent", not evidence of anything.
_FRESHNESS_RECENT_MAX_AGE = 1
_FRESHNESS_AGING_MAX_AGE = 3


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
        exemption_status=decode_exemption_status(raw),
    )


def _classify_freshness(filing_year: Optional[int]) -> str:
    """Purely factual filing-age bucket. Never a quality/health judgment."""
    if filing_year is None:
        return "unknown"
    age = datetime.datetime.now(datetime.timezone.utc).year - filing_year
    if age < 0:
        return "unknown"
    if age <= _FRESHNESS_RECENT_MAX_AGE:
        return "recent"
    if age <= _FRESHNESS_AGING_MAX_AGE:
        return "aging"
    return "outdated"


def _normalize_filing(raw: dict, *, ein: str, available: bool) -> Optional[FilingRecord]:
    """Convert one raw ProPublica filing object (from either
    `filings_with_data` or `filings_without_data`) into a FilingRecord.

    Returns None only if the record is missing the tax period entirely -
    such a record cannot even be identified, let alone selected.
    """
    tax_prd = raw.get("tax_prd")
    tax_prd_yr = raw.get("tax_prd_yr")
    if tax_prd is None and tax_prd_yr is None:
        return None

    form_code = raw.get("formtype")
    form_type = _FORM_TYPE_MAP.get(form_code, "unknown")

    filing_id = f"{ein}-{tax_prd if tax_prd is not None else tax_prd_yr}"

    return FilingRecord(
        filing_id=filing_id,
        ein=ein,
        tax_period=str(tax_prd) if tax_prd is not None else None,
        filing_year=tax_prd_yr,
        form_type=form_type,
        form_type_code=form_code,
        filing_date=None,  # Not exposed by this API - only the tax period is.
        source_url=f"https://projects.propublica.org/nonprofits/organizations/{ein.replace('-', '')}",
        document_url=raw.get("pdf_url") or None,
        available=available,
        freshness_status=_classify_freshness(tax_prd_yr),
        raw_metadata=raw,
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

    def get_organization_filings(
        self, ein: str
    ) -> tuple[Optional[OrganizationCandidate], list[FilingRecord]]:
        """Fetch an organization's filing history by exact EIN.

        Returns (organization_summary, filings) - organization_summary is
        None if the EIN has no record at all. Filings include both
        structured-data filings (`available=True`) and metadata-only ones
        (`available=False`, e.g. a very recent filing ProPublica hasn't
        processed yet) so callers can see the newest filing even when it
        isn't yet usable as financial evidence.

        A single timeout is retried once (infrastructure reliability, not
        agentic retry) before raising FilingAPITimeoutError.
        """
        digits = _digits_only(ein)
        if len(digits) != 9:
            raise FilingMalformedResponseError(
                user_message="Please provide a valid charity name or EIN.",
                log_detail=f"invalid EIN length for filing lookup: {len(digits)}",
            )

        logger.info("ProPublica filing fetch")
        response = None
        for attempt in (1, 2):
            try:
                response = self._client.get(f"/organizations/{digits}.json")
                break
            except httpx.TimeoutException as exc:
                if attempt == 2:
                    logger.error("ProPublica filing fetch timed out (after retry)")
                    raise FilingAPITimeoutError(log_detail=str(exc)) from exc
                logger.warning("ProPublica filing fetch timed out, retrying once")
            except httpx.RequestError as exc:
                logger.error("ProPublica filing fetch connection error")
                raise FilingAPIConnectionError(log_detail=str(exc)) from exc

        if response.status_code == 404:
            logger.info("ProPublica filing fetch: organization not found")
            return None, []

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            logger.error("ProPublica filing fetch HTTP error status=%s", exc.response.status_code)
            raise FilingAPIHTTPError(log_detail=str(exc)) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            logger.error("ProPublica filing fetch returned malformed JSON")
            raise FilingMalformedResponseError(log_detail=str(exc)) from exc

        org_raw = payload.get("organization")
        organization = _normalize_organization(org_raw) if isinstance(org_raw, dict) else None

        canonical_ein = f"{digits[:2]}-{digits[2:]}"
        if organization is not None and organization.ein != canonical_ein:
            logger.error("ProPublica filing fetch: organization EIN mismatch")
            raise FilingIdentityMismatchError(
                log_detail=f"requested {canonical_ein}, source organization reported {organization.ein}"
            )

        def _collect(raw_list, *, available: bool) -> list[FilingRecord]:
            collected = []
            for raw in raw_list:
                raw_ein = raw.get("ein")
                if raw_ein is not None and _digits_only(str(raw_ein)) != digits:
                    logger.warning("ProPublica filing fetch: dropping filing record with mismatched EIN")
                    continue
                if (record := _normalize_filing(raw, ein=canonical_ein, available=available)) is not None:
                    collected.append(record)
            return collected

        filings: list[FilingRecord] = _collect(
            payload.get("filings_with_data") or [], available=True
        ) + _collect(payload.get("filings_without_data") or [], available=False)

        logger.info("ProPublica filing fetch returned %d filing(s)", len(filings))
        return organization, filings

    def close(self) -> None:
        self._client.close()
