"""Tests for POST /api/v1/charities/{ein}/filings.

The filing services are faked at the route's import sites - no real
network or API calls happen in this suite.
"""
import pytest
from fastapi.testclient import TestClient

import app.api.routes.filings as filings_module
from app.core.config import get_settings
from app.core.errors import FilingNotFoundError, FilingParseError
from app.main import app
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord, FilingSelectionResult, FinancialEvidence

RED_CROSS = OrganizationCandidate(ein="53-0196605", name="American National Red Cross")

A_FILING = FilingRecord(
    filing_id="53-0196605-202306",
    ein="53-0196605",
    filing_year=2023,
    form_type="990",
    available=True,
)

AN_EVIDENCE = FinancialEvidence(
    filing_id="53-0196605-202306",
    ein="53-0196605",
    tax_year=2023,
    form_type="990",
    total_revenue=3217077611,
    fields_available=["total_revenue"],
    fields_missing=["program_service_expenses"],
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_filings_selected_with_evidence(client, monkeypatch):
    monkeypatch.setattr(
        filings_module, "fetch_filings", lambda ein, c: (RED_CROSS, [A_FILING])
    )
    monkeypatch.setattr(
        filings_module,
        "select_filing",
        lambda filings: FilingSelectionResult(
            status="selected", selected_filing=A_FILING, available_filings=filings, selection_reason="Selected the most recent usable Form 990 filing."
        ),
    )
    monkeypatch.setattr(filings_module, "parse_financial_evidence", lambda filing: AN_EVIDENCE)

    response = client.post("/api/v1/charities/53-0196605/filings")

    assert response.status_code == 200
    body = response.json()
    assert body["filing_status"] == "selected"
    assert body["organization_name"] == "American National Red Cross"
    assert body["financial_evidence"]["total_revenue"] == 3217077611
    assert body["financial_evidence"]["program_service_expenses"] is None


def test_filings_no_filing_on_record(client, monkeypatch):
    monkeypatch.setattr(filings_module, "fetch_filings", lambda ein, c: (RED_CROSS, []))
    monkeypatch.setattr(
        filings_module,
        "select_filing",
        lambda filings: FilingSelectionResult(status="no_filing", selection_reason="No filings were found."),
    )

    response = client.post("/api/v1/charities/53-0196605/filings")

    assert response.status_code == 200
    body = response.json()
    assert body["filing_status"] == "no_filing"
    assert body["financial_evidence"] is None


def test_filings_organization_not_found_returns_404(client, monkeypatch):
    def raise_not_found(ein, c):
        raise FilingNotFoundError()

    monkeypatch.setattr(filings_module, "fetch_filings", raise_not_found)

    response = client.post("/api/v1/charities/00-0000000/filings")

    assert response.status_code == 404


def test_filings_invalid_ein_returns_400(client):
    response = client.post("/api/v1/charities/not-an-ein/filings")
    assert response.status_code == 400


def test_filings_api_timeout_returns_504(client, monkeypatch):
    from app.core.errors import FilingAPITimeoutError

    def raise_timeout(ein, c):
        raise FilingAPITimeoutError()

    monkeypatch.setattr(filings_module, "fetch_filings", raise_timeout)

    response = client.post("/api/v1/charities/53-0196605/filings")

    assert response.status_code == 504


def test_filings_parse_failure_returns_500(client, monkeypatch):
    monkeypatch.setattr(filings_module, "fetch_filings", lambda ein, c: (RED_CROSS, [A_FILING]))
    monkeypatch.setattr(
        filings_module,
        "select_filing",
        lambda filings: FilingSelectionResult(status="selected", selected_filing=A_FILING, selection_reason="Selected."),
    )

    def raise_parse_error(filing):
        raise FilingParseError()

    monkeypatch.setattr(filings_module, "parse_financial_evidence", raise_parse_error)

    response = client.post("/api/v1/charities/53-0196605/filings")

    assert response.status_code == 500


def test_filings_response_never_leaks_api_key(client, monkeypatch):
    monkeypatch.setattr(filings_module, "fetch_filings", lambda ein, c: (RED_CROSS, []))
    monkeypatch.setattr(
        filings_module,
        "select_filing",
        lambda filings: FilingSelectionResult(status="no_filing", selection_reason="No filings were found."),
    )

    response = client.post("/api/v1/charities/53-0196605/filings")

    assert "sk-ant-test-key" not in response.text
