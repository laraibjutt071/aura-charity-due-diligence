"""Tests for the Phase 2 LangGraph workflow: intake -> lookup -> resolve.

Both the Claude provider and the ProPublica client are injected fakes -
this suite makes no real network or API calls.
"""
import json

from app.agents.graph import build_graph, get_graph
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
from app.schemas.charity import OrganizationCandidate


class FakeProvider(LLMProvider):
    def __init__(self, payload: dict):
        self._payload = payload

    def invoke(self, prompt, *, system=None):
        return LLMResponse(text=json.dumps(self._payload), model="fake-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-model", detail="fake")


class FakeClient:
    def __init__(self, candidates: list[OrganizationCandidate] | None = None, by_ein: OrganizationCandidate | None = None):
        self._candidates = candidates or []
        self._by_ein = by_ein

    def search_organizations(self, query, *, state=None, page=0):
        return self._candidates

    def get_organization(self, ein):
        return self._by_ein


RED_CROSS = OrganizationCandidate(
    ein="53-0196605", name="American National Red Cross", state="DC", city="Washington", classification="501(c)(3)"
)


def test_graph_compiles():
    graph = build_graph()
    assert graph is not None


def test_graph_handles_empty_query():
    graph = build_graph(llm_provider=FakeProvider({}), propublica_client=FakeClient())
    result = graph.invoke({"user_query": ""})

    assert result["status"] == "intake_empty_query"
    assert result.get("identity_status") is None


def test_intake_node_produces_structured_query():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(llm_provider=provider, propublica_client=FakeClient(candidates=[RED_CROSS]))

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["charity_query"]["charity_name"] == "American National Red Cross"
    assert result["charity_query"]["state"] == "DC"


def test_full_pipeline_verified_route():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(llm_provider=provider, propublica_client=FakeClient(candidates=[RED_CROSS]))

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["status"] == "identity_verified"
    assert result["identity_status"] == "verified"
    assert result["identity_confidence"] == "HIGH"
    assert result["selected_organization"]["ein"] == "53-0196605"


def test_full_pipeline_ambiguous_route():
    provider = FakeProvider({"charity_name": "Red Cross", "state": None, "ein": None})
    candidates = [
        OrganizationCandidate(ein="53-0196605", name="American National Red Cross", state="DC"),
        OrganizationCandidate(ein="11-2233445", name="Red Cross of Central Ohio", state="OH"),
        OrganizationCandidate(ein="22-3344556", name="Red Cross Foundation", state="CA"),
    ]
    graph = build_graph(llm_provider=provider, propublica_client=FakeClient(candidates=candidates))

    result = graph.invoke({"user_query": "Check Red Cross"})

    assert result["status"] == "identity_ambiguous"
    assert result["identity_status"] == "ambiguous"
    assert result["selected_organization"] is None
    assert len(result["candidates"]) >= 2


def test_full_pipeline_not_found_route():
    provider = FakeProvider({"charity_name": "Totally Fictional Charity Name", "state": None, "ein": None})
    graph = build_graph(llm_provider=provider, propublica_client=FakeClient(candidates=[]))

    result = graph.invoke({"user_query": "Check Totally Fictional Charity Name"})

    assert result["status"] == "identity_not_found"
    assert result["identity_status"] == "not_found"
    assert result["selected_organization"] is None


def test_ein_query_uses_get_organization_not_search():
    provider = FakeProvider({"charity_name": None, "state": None, "ein": None})
    client = FakeClient(by_ein=RED_CROSS)
    graph = build_graph(llm_provider=provider, propublica_client=client)

    result = graph.invoke({"user_query": "Check EIN 53-0196605"})

    assert result["identity_status"] == "verified"
    assert result["selected_organization"]["ein"] == "53-0196605"


def test_state_preserves_user_query_and_phase1_fields_across_pipeline():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(llm_provider=provider, propublica_client=FakeClient(candidates=[RED_CROSS]))

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["user_query"] == "Check American Red Cross in DC"
    # Phase 1 reserved fields must never be fabricated by Phase 2 nodes.
    assert result.get("organization") is None
    assert result.get("financial_metrics") is None
    assert result.get("final_verdict") is None


def test_get_graph_is_cached():
    first = get_graph()
    second = get_graph()
    assert first is second
