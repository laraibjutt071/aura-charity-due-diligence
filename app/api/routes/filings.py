"""Phase 3 Form 990 filing endpoint.

This endpoint takes an EIN directly (no natural-language understanding
needed), so it calls the filing services directly rather than running the
full LangGraph - which is oriented around interpreting a free-text query.
"""
from fastapi import APIRouter

from app.core.config import get_settings
from app.core.errors import InvalidEINError
from app.core.logging import get_logger
from app.schemas.charity import normalize_ein
from app.schemas.filing import FilingInvestigationResponse
from app.services.filing_selection import select_filing
from app.services.filing_service import fetch_filings
from app.services.form990_parser import parse_financial_evidence
from app.services.propublica_client import ProPublicaClient

router = APIRouter(prefix="/api/v1/charities", tags=["filings"])
logger = get_logger("api.filings")


@router.post("/{ein}/filings", response_model=FilingInvestigationResponse)
async def get_charity_filings(ein: str) -> FilingInvestigationResponse:
    try:
        normalized_ein = normalize_ein(ein)
    except ValueError:
        raise InvalidEINError()

    client = ProPublicaClient(timeout=get_settings().propublica_timeout)
    organization, filings = fetch_filings(normalized_ein, client)

    selection = select_filing(filings)
    financial_evidence = None
    if selection.status == "selected" and selection.selected_filing:
        financial_evidence = parse_financial_evidence(selection.selected_filing)

    logger.info("Filing investigation result: ein=%s status=%s", normalized_ein, selection.status)

    return FilingInvestigationResponse(
        ein=normalized_ein,
        organization_name=organization.name if organization else None,
        filing_status=selection.status,
        selection_reason=selection.selection_reason,
        selected_filing=selection.selected_filing,
        financial_evidence=financial_evidence,
        available_filings=selection.available_filings,
    )
