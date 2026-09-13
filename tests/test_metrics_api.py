"""Tests for POST /api/v1/charities/{ein}/financial-metrics.

The filing/metrics services are faked at the route's import sites - no
real network or API calls happen in this suite.
"""
import pytest
from fastapi.testclient import TestClient

import app.api.routes.metrics as metrics_module
from app.core.config import get_settings
from app.core.errors import FilingNotFoundError
from app.main import app
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord, FilingSelectionResult, FinancialEvidence
from app.schemas.metrics import FinancialMetric, FinancialMetricsResult

RED_CROSS = OrganizationCandidate(ein="53-0196605", name="American National Red Cross")

A_FILING = FilingRecord(
    filing_id="53-0196605-202306", ein="53-0196605", filing_year=2023, form_type="990", available=True,
)

AN_EVIDENCE = FinancialEvidence(
    filing_id="53-0196605-202306", ein="53-0196605", tax_year=2023, form_type="990",
    total_revenue=3217077611, total_expenses=2971106889,
    fields_available=["total_revenue", "total_expenses"], fields_missing=["program_service_expenses"],
)

A_METRICS_RESULT = FinancialMetricsResult(
    filing_id="53-0196605-202306", ein="53-0196605", tax_year=2023, filing_freshness="recent",
    metrics_status="partial",
    metrics=[
        FinancialMetric(
            metric="revenue_expense_ratio", label="Revenue to Expense Ratio", value=1.08, unit="ratio",
            formula="total_revenue / total_expenses", input_fields=["total_revenue", "total_expenses"],
            calculation_status="calculated",
        ),
        FinancialMetric(
            metric="program_expense_ratio", label="Program Expense Ratio", unit="percent",
            formula="program_service_expenses / total_expenses × 100",
            input_fields=["program_service_expenses", "total_expenses"],
            calculation_status="not_calculable",
            calculation_reason="Missing required field(s) in the source filing: program_service_expenses.",
        ),
    ],
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_metrics_selected_with_partial_results(client, monkeypatch):
    monkeypatch.setattr(metrics_module, "fetch_filings", lambda ein, c: (RED_CROSS, [A_FILING]))
    monkeypatch.setattr(
        metrics_module, "select_filing",
        lambda filings: FilingSelectionResult(status="selected", selected_filing=A_FILING, available_filings=filings, selection_reason="Selected."),
    )
    monkeypatch.setattr(metrics_module, "parse_financial_evidence", lambda filing: AN_EVIDENCE)
    monkeypatch.setattr(metrics_module, "compute_financial_metrics", lambda evidence, filing=None: A_METRICS_RESULT)

    response = client.post("/api/v1/charities/53-0196605/financial-metrics")

    assert response.status_code == 200
    body = response.json()
    assert body["filing_status"] == "selected"
    assert body["organization_name"] == "American National Red Cross"
    assert body["financial_metrics"]["metrics_status"] == "partial"
    metrics_by_key = {m["metric"]: m for m in body["financial_metrics"]["metrics"]}
    assert metrics_by_key["revenue_expense_ratio"]["calculation_status"] == "calculated"
    assert metrics_by_key["program_expense_ratio"]["calculation_status"] == "not_calculable"
    assert metrics_by_key["program_expense_ratio"]["value"] is None


def test_metrics_no_filing_returns_no_metrics(client, monkeypatch):
    monkeypatch.setattr(metrics_module, "fetch_filings", lambda ein, c: (RED_CROSS, []))
    monkeypatch.setattr(
        metrics_module, "select_filing",
        lambda filings: FilingSelectionResult(status="no_filing", selection_reason="No filings were found."),
    )

    response = client.post("/api/v1/charities/53-0196605/financial-metrics")

    assert response.status_code == 200
    body = response.json()
    assert body["filing_status"] == "no_filing"
    assert body["financial_metrics"] is None
    assert body["financial_evidence"] is None


def test_metrics_organization_not_found_returns_404(client, monkeypatch):
    def raise_not_found(ein, c):
        raise FilingNotFoundError()

    monkeypatch.setattr(metrics_module, "fetch_filings", raise_not_found)

    response = client.post("/api/v1/charities/00-0000000/financial-metrics")

    assert response.status_code == 404


def test_metrics_invalid_ein_returns_400(client):
    response = client.post("/api/v1/charities/not-an-ein/financial-metrics")
    assert response.status_code == 400


def test_metrics_response_never_leaks_api_key(client, monkeypatch):
    monkeypatch.setattr(metrics_module, "fetch_filings", lambda ein, c: (RED_CROSS, []))
    monkeypatch.setattr(
        metrics_module, "select_filing",
        lambda filings: FilingSelectionResult(status="no_filing", selection_reason="No filings were found."),
    )

    response = client.post("/api/v1/charities/53-0196605/financial-metrics")

    assert "sk-ant-test-key" not in response.text


def test_metrics_never_contains_health_judgment_language(client, monkeypatch):
    monkeypatch.setattr(metrics_module, "fetch_filings", lambda ein, c: (RED_CROSS, [A_FILING]))
    monkeypatch.setattr(
        metrics_module, "select_filing",
        lambda filings: FilingSelectionResult(status="selected", selected_filing=A_FILING, selection_reason="Selected."),
    )
    monkeypatch.setattr(metrics_module, "parse_financial_evidence", lambda filing: AN_EVIDENCE)
    monkeypatch.setattr(metrics_module, "compute_financial_metrics", lambda evidence, filing=None: A_METRICS_RESULT)

    response = client.post("/api/v1/charities/53-0196605/financial-metrics")

    body_lower = response.text.lower()
    for forbidden in ("excellent", "poor", "healthy", "risky", "recommend donating", "grade"):
        assert forbidden not in body_lower
