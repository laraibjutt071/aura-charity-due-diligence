"""Tests for the filing_service orchestration layer.

The ProPublicaClient dependency is a fake here - HTTP-level behavior is
covered separately in test_propublica_client.py.
"""
import pytest

from app.core.errors import FilingNotFoundError
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord
from app.services.filing_service import fetch_filings

RED_CROSS = OrganizationCandidate(ein="53-0196605", name="American National Red Cross")

A_FILING = FilingRecord(
    filing_id="53-0196605-202306",
    ein="53-0196605",
    filing_year=2023,
    form_type="990",
    available=True,
)


class FakeClient:
    def __init__(self, organization=None, filings=None):
        self._organization = organization
        self._filings = filings or []

    def get_organization_filings(self, ein):
        return self._organization, self._filings


def test_fetch_filings_returns_organization_and_filings():
    client = FakeClient(organization=RED_CROSS, filings=[A_FILING])
    organization, filings = fetch_filings("53-0196605", client)

    assert organization.ein == "53-0196605"
    assert len(filings) == 1


def test_fetch_filings_with_organization_but_no_filings_is_not_an_error():
    client = FakeClient(organization=RED_CROSS, filings=[])
    organization, filings = fetch_filings("53-0196605", client)

    assert organization is not None
    assert filings == []


def test_fetch_filings_raises_not_found_when_ein_has_no_record():
    client = FakeClient(organization=None, filings=[])
    with pytest.raises(FilingNotFoundError):
        fetch_filings("00-0000000", client)
