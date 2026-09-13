"""Filing retrieval orchestration for Phase 3.

Thin layer between the LangGraph `filing_fetch` node (and the FastAPI
filings endpoint) and the ProPublica client - keeps node/route code free
of any knowledge of the underlying HTTP client or raw response shape.
"""
from typing import Optional

from app.core.errors import FilingNotFoundError
from app.core.logging import get_logger
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord
from app.services.propublica_client import ProPublicaClient

logger = get_logger("services.filing_service")


def fetch_filings(
    ein: str, client: ProPublicaClient
) -> tuple[Optional[OrganizationCandidate], list[FilingRecord]]:
    """Retrieve every filing on record for a verified EIN.

    Raises FilingNotFoundError if the EIN has no record at all in the
    source registry. Returns (organization, filings) - `filings` may be an
    empty list even when the organization exists (no filings on record),
    which callers should treat as `no_filing` rather than an error.
    """
    organization, filings = client.get_organization_filings(ein)
    if organization is None and not filings:
        logger.info("Filing fetch: no record found for EIN")
        raise FilingNotFoundError()

    logger.info("Filing fetch: %d filing(s) on record", len(filings))
    return organization, filings
