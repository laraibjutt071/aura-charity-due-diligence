"""Optional live integration test against the real ProPublica API.

Skipped unless RUN_LIVE_INTEGRATION_TESTS=true, so the normal test suite
never depends on network access or ProPublica's availability. Uses a
stable, well-known public charity (American Red Cross, EIN 53-0196605) as
the query target - but the assertions are intentionally loose, since
external services can change their data or shape over time.
"""
import os

import pytest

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
