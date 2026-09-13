"""Optional live integration test against the real ProPublica API.

Skipped unless RUN_LIVE_INTEGRATION_TESTS=true, so the normal test suite
never depends on network access or ProPublica's availability. Uses a
stable, well-known public charity (American Red Cross, EIN 53-0196605) as
the query target - but the assertions are intentionally loose, since
external services can change their data or shape over time.
"""
import os

import pytest

from app.services.filing_selection import select_filing
from app.services.financial_metrics import compute_financial_metrics
from app.services.form990_parser import parse_financial_evidence
from app.services.propublica_client import ProPublicaClient

RUN_LIVE = os.getenv("RUN_LIVE_INTEGRATION_TESTS", "false").lower() == "true"


@pytest.mark.live_integration
@pytest.mark.skipif(not RUN_LIVE, reason="RUN_LIVE_INTEGRATION_TESTS is not enabled")
def test_live_ein_lookup_returns_red_cross():
    client = ProPublicaClient()
    org = client.get_organization("53-0196605")

    assert org is not None
    assert org.ein == "53-0196605"
    assert "red cross" in org.name.lower()


@pytest.mark.live_integration
@pytest.mark.skipif(not RUN_LIVE, reason="RUN_LIVE_INTEGRATION_TESTS is not enabled")
def test_live_name_search_returns_results():
    client = ProPublicaClient()
    results = client.search_organizations("Red Cross")

    assert len(results) > 0
    assert all(r.ein for r in results)


@pytest.mark.live_integration
@pytest.mark.skipif(not RUN_LIVE, reason="RUN_LIVE_INTEGRATION_TESTS is not enabled")
def test_live_filing_pipeline_end_to_end():
    """Exercises fetch -> select -> parse against the real API.

    At the time this was written, the Red Cross's most recent filing
    (2024) had no structured data yet, so this also verifies the real
    "newest filing unusable, fall back to next" selection path - not just
    a synthetic one. Assertions are loose enough to tolerate the source
    eventually processing that filing.
    """
    client = ProPublicaClient()
    organization, filings = client.get_organization_filings("53-0196605")

    assert organization is not None
    assert len(filings) > 5  # Red Cross has filed for many years.

    selection = select_filing(filings)
    assert selection.status == "selected"
    assert selection.selected_filing.form_type == "990"

    evidence = parse_financial_evidence(selection.selected_filing)
    assert evidence.total_revenue is not None
    assert evidence.total_revenue > 0
    # Verified live: ProPublica's structured extract genuinely does not
    # expose a program/management/fundraising expense breakdown.
    assert evidence.program_service_expenses is None
    assert "program_service_expenses" in evidence.fields_missing


@pytest.mark.live_integration
@pytest.mark.skipif(not RUN_LIVE, reason="RUN_LIVE_INTEGRATION_TESTS is not enabled")
def test_live_financial_metrics_end_to_end():
    """Exercises the full fetch -> select -> parse -> compute pipeline.

    Confirms against real data that the ratios requiring a program/
    management/fundraising breakdown are honestly not_calculable, while
    metrics needing only the always-available core fields (revenue,
    expenses, assets, liabilities) are genuinely calculated.
    """
    client = ProPublicaClient()
    _organization, filings = client.get_organization_filings("53-0196605")
    selection = select_filing(filings)
    evidence = parse_financial_evidence(selection.selected_filing)

    result = compute_financial_metrics(evidence, selection.selected_filing)

    assert result.metrics_status == "partial"
    metrics_by_key = {m.metric: m for m in result.metrics}
    assert metrics_by_key["revenue_expense_ratio"].calculation_status == "calculated"
    assert metrics_by_key["program_expense_ratio"].calculation_status == "not_calculable"


@pytest.mark.live_integration
@pytest.mark.skipif(not RUN_LIVE, reason="RUN_LIVE_INTEGRATION_TESTS is not enabled")
def test_live_grants_paid_ratio_calculable_for_a_real_foundation():
    """Gates Foundation Trust (Form 990-PF) genuinely reports grants paid,
    so this ratio should be calculable where Form 990/990-EZ's version
    is not."""
    client = ProPublicaClient()
    _organization, filings = client.get_organization_filings("91-1663695")
    selection = select_filing(filings)
    evidence = parse_financial_evidence(selection.selected_filing)

    result = compute_financial_metrics(evidence, selection.selected_filing)

    metrics_by_key = {m.metric: m for m in result.metrics}
    assert metrics_by_key["grants_paid_ratio"].calculation_status == "calculated"
    assert metrics_by_key["grants_paid_ratio"].value > 0
