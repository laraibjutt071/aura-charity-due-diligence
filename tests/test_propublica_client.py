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
)
from app.services.propublica_client import BASE_URL, ProPublicaClient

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
