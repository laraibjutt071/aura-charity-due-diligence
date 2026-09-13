"""Phase 4 financial metrics endpoint.

Takes an EIN directly (same rationale as app/api/routes/filings.py), so it
calls the filing + metrics services directly rather than running the full
LangGraph. Deliberately does not duplicate app/services/filing_service.py
etc. - it composes the exact same functions the graph's nodes call.
"""
from fastapi import APIRouter

from app.core.config import get_settings
from app.core.errors import InvalidEINError
from app.core.logging import get_logger
from app.schemas.charity import normalize_ein
from app.schemas.metrics import FinancialMetricsResponse
from app.services.filing_selection import select_filing
from app.services.filing_service import fetch_filings
from app.services.financial_metrics import compute_financial_metrics
from app.services.form990_parser import parse_financial_evidence
from app.services.propublica_client import ProPublicaClient

router = APIRouter(prefix="/api/v1/charities", tags=["metrics"])
logger = get_logger("api.metrics")


@router.post("/{ein}/financial-metrics", response_model=FinancialMetricsResponse)
async def get_financial_metrics(ein: str) -> FinancialMetricsResponse:
    try:
        normalized_ein = normalize_ein(ein)
    except ValueError:
        raise InvalidEINError()

    client = ProPublicaClient(timeout=get_settings().propublica_timeout)
    organization, filings = fetch_filings(normalized_ein, client)

    selection = select_filing(filings)
    financial_evidence = None
    financial_metrics = None
    if selection.status == "selected" and selection.selected_filing:
        financial_evidence = parse_financial_evidence(selection.selected_filing)
        financial_metrics = compute_financial_metrics(financial_evidence, selection.selected_filing)

    logger.info(
        "Financial metrics result: ein=%s filing_status=%s metrics_status=%s",
        normalized_ein, selection.status, financial_metrics.metrics_status if financial_metrics else "n/a",
    )

    return FinancialMetricsResponse(
        ein=normalized_ein,
        organization_name=organization.name if organization else None,
        filing_status=selection.status,
        selection_reason=selection.selection_reason,
        financial_evidence=financial_evidence,
        financial_metrics=financial_metrics,
    )
