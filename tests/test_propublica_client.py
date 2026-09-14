"""Tests for the ProPublica Nonprofit Explorer client.

All HTTP is mocked via httpx.MockTransport - this suite never makes a
real network call.
"""
import httpx
import pytest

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
from app.services.propublica_client import BASE_URL, ProPublicaClient

SAMPLE_FILING_WITH_DATA = {
    "tax_prd": 202306,
    "tax_prd_yr": 2023,
    "formtype": 0,
    "pdf_url": "https://projects.propublica.org/nonprofits/download-filing?path=example990.pdf",
    "updated": "2025-08-05T16:09:45.876Z",
    "totrevenue": 3217077611,
    "totfuncexpns": 2971106889,
    "totassetsend": 4028321133,
    "totliabend": 1008326202,
    "totnetassetend": 3019994931,
    "totcntrbgfts": 919126379,
    "ein": 530196605,
}

SAMPLE_FILING_WITHOUT_DATA = {
    "tax_prd": 202406,
    "tax_prd_yr": 2024,
    "formtype": 0,
    "formtype_str": "990",
    "pdf_url": "https://projects.propublica.org/nonprofits/download-filing?path=example990_2024.pdf",
}

SAMPLE_ORG = {
    "ein": 530196605,
    "strein": "53-0196605",
    "name": "American National Red Cross",
    "sub_name": None,
    "address": "431 18th St NW",
    "city": "Washington",
    "state": "DC",
    "zipcode": "20006",
    "subseccd": 3,
    "ntee_code": "P20",
    "guidestar_url": "https://www.guidestar.org/profile/53-0196605",
    "nccs_url": None,
    "updated": "2024-01-01",
}


def make_client(handler) -> ProPublicaClient:
    transport = httpx.MockTransport(handler)
    httpx_client = httpx.Client(base_url=BASE_URL, transport=transport)
    return ProPublicaClient(client=httpx_client)


def test_search_organizations_success():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/search.json")
        return httpx.Response(200, json={"total_results": 1, "organizations": [SAMPLE_ORG]})

    client = make_client(handler)
    results = client.search_organizations("Red Cross")

    assert len(results) == 1
    assert results[0].ein == "53-0196605"
    assert results[0].name == "American National Red Cross"
    assert results[0].classification == "501(c)(3)"
    assert results[0].source == "ProPublica Nonprofit Explorer"


def test_search_organizations_passes_state_filter():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["params"] = dict(request.url.params)
        return httpx.Response(200, json={"organizations": []})

    client = make_client(handler)
    client.search_organizations("Red Cross", state="DC")

    assert captured["params"]["state[id]"] == "DC"


def test_search_organizations_empty_results():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"total_results": 0, "organizations": []})

    client = make_client(handler)
    results = client.search_organizations("Nonexistent Charity XYZ123")

    assert results == []


def test_search_organizations_malformed_response_missing_key():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"total_results": 0})

    client = make_client(handler)
    with pytest.raises(CharityLookupResponseError):
        client.search_organizations("Red Cross")


def test_search_organizations_malformed_json():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not json")

    client = make_client(handler)
    with pytest.raises(CharityLookupResponseError):
        client.search_organizations("Red Cross")


def test_search_organizations_drops_records_missing_ein_or_name():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"organizations": [{"name": "Missing EIN Org"}, SAMPLE_ORG]}
        )

    client = make_client(handler)
    results = client.search_organizations("Red Cross")

    assert len(results) == 1
    assert results[0].name == "American National Red Cross"


def test_search_organizations_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    client = make_client(handler)
    with pytest.raises(CharityLookupTimeoutError):
        client.search_organizations("Red Cross")


def test_search_organizations_connection_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection failed", request=request)

    client = make_client(handler)
    with pytest.raises(CharityLookupConnectionError):
        client.search_organizations("Red Cross")


def test_search_organizations_http_error_status():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "internal"})

    client = make_client(handler)
    with pytest.raises(CharityLookupResponseError):
        client.search_organizations("Red Cross")


def test_get_organization_by_ein_success():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/organizations/530196605.json")
        return httpx.Response(200, json={"organization": SAMPLE_ORG, "filings_with_data": []})

    client = make_client(handler)
    org = client.get_organization("53-0196605")

    assert org is not None
    assert org.ein == "53-0196605"
    assert org.city == "Washington"


def test_get_organization_decodes_irs_exemption_status_when_present():
    """SAMPLE_ORG doesn't include these codes - a real, richer raw
    response (matching what /organizations/{ein}.json actually returns,
    verified live this session) does, and get_organization() must
    surface the decoded result on the returned OrganizationCandidate."""
    raw_with_exemption = {
        **SAMPLE_ORG, "deductibility_code": 1, "foundation_code": 15,
        "exempt_organization_status_code": 1, "ruling_date": "1938-12-01",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"organization": raw_with_exemption, "filings_with_data": []})

    client = make_client(handler)
    org = client.get_organization("53-0196605")

    assert org.exemption_status is not None
    assert org.exemption_status.deductibility_status == "Contributions are deductible."
    assert org.exemption_status.is_private_foundation is False


def test_get_organization_exemption_status_is_none_when_codes_absent():
    """SAMPLE_ORG (as used by every other test in this file) has none of
    the exemption codes - confirms the absence is reported honestly as
    `None`, never a fabricated default."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"organization": SAMPLE_ORG, "filings_with_data": []})

    client = make_client(handler)
    org = client.get_organization("53-0196605")

    assert org.exemption_status is None


def test_get_organization_not_found_returns_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    client = make_client(handler)
    org = client.get_organization("00-0000000")

    assert org is None


def test_get_organization_rejects_invalid_ein_format():
    client = make_client(lambda request: httpx.Response(200, json={}))
    with pytest.raises(CharityLookupResponseError):
        client.get_organization("not-an-ein")


def test_get_organization_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    client = make_client(handler)
    with pytest.raises(CharityLookupTimeoutError):
        client.get_organization("53-0196605")


# --- get_organization_filings (Phase 3) ---


def test_get_organization_filings_success_multiple_filings():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "organization": SAMPLE_ORG,
                "filings_with_data": [SAMPLE_FILING_WITH_DATA],
                "filings_without_data": [SAMPLE_FILING_WITHOUT_DATA],
            },
        )

    client = make_client(handler)
    organization, filings = client.get_organization_filings("53-0196605")

    assert organization.ein == "53-0196605"
    assert len(filings) == 2
    with_data = next(f for f in filings if f.available)
    without_data = next(f for f in filings if not f.available)
    assert with_data.filing_year == 2023
    assert with_data.form_type == "990"
    assert with_data.raw_metadata["totrevenue"] == 3217077611
    assert without_data.filing_year == 2024
    assert without_data.available is False


def test_get_organization_filings_no_filings():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"organization": SAMPLE_ORG, "filings_with_data": [], "filings_without_data": []}
        )

    client = make_client(handler)
    organization, filings = client.get_organization_filings("53-0196605")

    assert organization is not None
    assert filings == []


def test_get_organization_filings_org_not_found():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    client = make_client(handler)
    organization, filings = client.get_organization_filings("00-0000000")

    assert organization is None
    assert filings == []


def test_get_organization_filings_timeout_retries_once_then_succeeds():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            raise httpx.TimeoutException("timed out", request=request)
        return httpx.Response(
            200, json={"organization": SAMPLE_ORG, "filings_with_data": [SAMPLE_FILING_WITH_DATA], "filings_without_data": []}
        )

    client = make_client(handler)
    organization, filings = client.get_organization_filings("53-0196605")

    assert calls["count"] == 2
    assert len(filings) == 1


def test_get_organization_filings_timeout_twice_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    client = make_client(handler)
    with pytest.raises(FilingAPITimeoutError):
        client.get_organization_filings("53-0196605")


def test_get_organization_filings_connection_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection failed", request=request)

    client = make_client(handler)
    with pytest.raises(FilingAPIConnectionError):
        client.get_organization_filings("53-0196605")


def test_get_organization_filings_http_429():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited"})

    client = make_client(handler)
    with pytest.raises(FilingAPIHTTPError):
        client.get_organization_filings("53-0196605")


def test_get_organization_filings_http_500():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "internal"})

    client = make_client(handler)
    with pytest.raises(FilingAPIHTTPError):
        client.get_organization_filings("53-0196605")


def test_get_organization_filings_malformed_json():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not json")

    client = make_client(handler)
    with pytest.raises(FilingMalformedResponseError):
        client.get_organization_filings("53-0196605")


def test_get_organization_filings_skips_records_missing_tax_period():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "organization": SAMPLE_ORG,
                "filings_with_data": [{"totrevenue": 1000, "ein": 530196605}],  # no tax_prd/tax_prd_yr
                "filings_without_data": [],
            },
        )

    client = make_client(handler)
    _organization, filings = client.get_organization_filings("53-0196605")

    assert filings == []


def test_get_organization_filings_document_only_metadata_marked_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "organization": SAMPLE_ORG,
                "filings_with_data": [],
                "filings_without_data": [SAMPLE_FILING_WITHOUT_DATA],
            },
        )

    client = make_client(handler)
    _organization, filings = client.get_organization_filings("53-0196605")

    assert len(filings) == 1
    assert filings[0].available is False
    assert filings[0].document_url is not None


def test_get_organization_filings_rejects_invalid_ein_format():
    client = make_client(lambda request: httpx.Response(200, json={}))
    with pytest.raises(FilingMalformedResponseError):
        client.get_organization_filings("not-an-ein")


def test_get_organization_filings_identity_mismatch():
    mismatched_org = {**SAMPLE_ORG, "ein": 999999999, "strein": "99-9999999"}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"organization": mismatched_org, "filings_with_data": [], "filings_without_data": []}
        )

    client = make_client(handler)
    with pytest.raises(FilingIdentityMismatchError):
        client.get_organization_filings("53-0196605")


def test_get_organization_filings_drops_records_with_mismatched_ein():
    bad_filing = {**SAMPLE_FILING_WITH_DATA, "ein": 111111111}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"organization": SAMPLE_ORG, "filings_with_data": [bad_filing], "filings_without_data": []},
        )

    client = make_client(handler)
    _organization, filings = client.get_organization_filings("53-0196605")

    assert filings == []
