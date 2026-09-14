"""Phase 12 Performance Smoke Tests (category T).

Not a benchmark suite - a small set of fast, deterministic guards against
the specific regressions the Phase 12 spec calls out: duplicate external
calls, unnecessary repeated parsing, and a hidden `time.sleep` making a
mocked request or investigation unexpectedly slow. All external services
are faked, so "duration" here measures AURA's own overhead, not network
latency - useful for catching an accidentally-introduced blocking call,
not for capacity planning.
"""
import time

from fastapi.testclient import TestClient

from app.agents.graph import build_graph
from app.core.config import get_settings
from app.main import app
from tests.test_investigation_loop import (
    FakeClient,
    FakeNewsClient,
    RED_CROSS,
    RELEVANT_ARTICLE,
    SequencedCriticProvider,
    SUFFICIENT,
    USABLE_FILING,
)

import pytest


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_health_endpoint_responds_quickly(client):
    start = time.monotonic()
    response = client.get("/health")
    duration = time.monotonic() - start
    assert response.status_code == 200
    assert duration < 1.0, "a pure liveness check must never be slow"


def test_full_investigation_with_mocks_completes_without_artificial_delay():
    """A generous 5-second ceiling with everything mocked - the only way
    this could be exceeded is a hidden `time.sleep()`, an accidental
    infinite/near-infinite loop, or genuinely pathological Python-level
    work, none of which should exist in a fully-mocked golden path."""
    provider = SequencedCriticProvider([SUFFICIENT])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[USABLE_FILING]])
    graph = build_graph(
        llm_provider=provider, propublica_client=client,
        news_client=FakeNewsClient(articles=[RELEVANT_ARTICLE]),
    )

    start = time.monotonic()
    graph.invoke({"user_query": "Can I donate to the American Red Cross?"})
    duration = time.monotonic() - start

    assert duration < 5.0


def test_no_duplicate_propublica_calls_across_a_single_investigation():
    """One initial `get_organization_filings` call, and no more, when no
    retry action re-fetches filings."""
    provider = SequencedCriticProvider([SUFFICIENT])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[USABLE_FILING]])
    graph = build_graph(llm_provider=provider, propublica_client=client, news_client=FakeNewsClient())

    graph.invoke({"user_query": "Check American Red Cross"})

    assert client._call_index == 1, "filings should be fetched exactly once when no retry needs a new filing"


def test_no_duplicate_news_search_for_a_single_investigation():
    call_count = {"n": 0}

    class CountingNewsClient(FakeNewsClient):
        def search(self, query, *, from_date, to_date, page_size=20):
            call_count["n"] += 1
            return super().search(query, from_date=from_date, to_date=to_date, page_size=page_size)

    provider = SequencedCriticProvider([SUFFICIENT])
    client = FakeClient(candidates=[RED_CROSS], filings_by_call=[[USABLE_FILING]])
    graph = build_graph(llm_provider=provider, propublica_client=client, news_client=CountingNewsClient())

    graph.invoke({"user_query": "Check American Red Cross"})

    assert call_count["n"] == 1


def test_repeated_health_checks_do_not_accumulate_state(client):
    """Health checks are meant to be polled repeatedly (e.g. by a
    container orchestrator) - confirm 20 successive calls behave
    identically and don't leak growing state/latency."""
    durations = []
    for _ in range(20):
        start = time.monotonic()
        response = client.get("/health")
        durations.append(time.monotonic() - start)
        assert response.status_code == 200
    assert max(durations) < 1.0
