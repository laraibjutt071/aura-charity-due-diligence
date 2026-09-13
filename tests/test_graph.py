"""Tests for the AURA LangGraph workflow:
intake -> charity_lookup -> resolve_identity -> filing_fetch -> filing_select
-> filing_parse -> financial_health.

Both the Claude provider and the ProPublica client are injected fakes -
this suite makes no real network or API calls.
"""
import json

from app.agents.graph import build_graph, get_graph
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord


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
    def __init__(
        self,
        candidates: list[OrganizationCandidate] | None = None,
        by_ein: OrganizationCandidate | None = None,
        filings: list[FilingRecord] | None = None,
    ):
        self._candidates = candidates or []
        self._by_ein = by_ein
        self._filings = filings if filings is not None else []

    def search_organizations(self, query, *, state=None, page=0):
        return self._candidates

    def get_organization(self, ein):
        return self._by_ein

    def get_organization_filings(self, ein):
        return self._by_ein, self._filings


RED_CROSS = OrganizationCandidate(
    ein="53-0196605", name="American National Red Cross", state="DC", city="Washington", classification="501(c)(3)"
)

USABLE_FILING = FilingRecord(
    filing_id="53-0196605-202306",
    ein="53-0196605",
    tax_period="202306",
    filing_year=2023,
    form_type="990",
    form_type_code=0,
    document_url="https://example.org/filing.pdf",
    available=True,
    freshness_status="recent",
    raw_metadata={
        "totrevenue": 3217077611,
        "totfuncexpns": 2971106889,
        "totassetsend": 4028321133,
        "totliabend": 1008326202,
        "totnetassetend": 3019994931,
        "totcntrbgfts": 919126379,
    },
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


def test_full_pipeline_verified_route_with_no_filings():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(llm_provider=provider, propublica_client=FakeClient(candidates=[RED_CROSS], filings=[]))

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["identity_status"] == "verified"
    assert result["identity_confidence"] == "HIGH"
    assert result["selected_organization"]["ein"] == "53-0196605"
    # No filings on record -> filing_select correctly reports no_filing,
    # not a fabricated evidence set.
    assert result["filing_status"] == "no_filing"
    assert result["financial_evidence_status"] == "unavailable"
    assert result["financial_evidence"] is None
    # No evidence -> financial_health correctly reports unavailable, not a
    # fabricated metrics set.
    assert result["financial_metrics_status"] == "unavailable"
    assert result["financial_metrics"] is None
    assert result["status"] == "metrics_unavailable"


def test_full_pipeline_verified_route_with_usable_filing():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(
        llm_provider=provider,
        propublica_client=FakeClient(candidates=[RED_CROSS], filings=[USABLE_FILING]),
    )

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["identity_status"] == "verified"
    assert result["filing_status"] == "selected"
    assert result["selected_filing"]["filing_id"] == "53-0196605-202306"
    assert result["financial_evidence_status"] == "available"

    evidence = result["financial_evidence"]
    assert evidence["total_revenue"] == 3217077611
    assert evidence["ein"] == "53-0196605"
    # Fields the source genuinely doesn't report must stay null, not 0.
    assert evidence["program_service_expenses"] is None
    assert "program_service_expenses" in evidence["fields_missing"]

    # Phase 4: some metrics are calculable from the 6 available fields
    # (revenue/expenses/assets/liabilities), others genuinely are not
    # (anything needing program/management/fundraising expenses).
    assert result["financial_metrics_status"] == "partial"
    assert result["status"] == "metrics_partial"
    metrics_by_key = {m["metric"]: m for m in result["financial_metrics"]["metrics"]}
    assert metrics_by_key["revenue_expense_ratio"]["calculation_status"] == "calculated"
    assert metrics_by_key["revenue_expense_ratio"]["value"] > 0
    assert metrics_by_key["program_expense_ratio"]["calculation_status"] == "not_calculable"
    assert metrics_by_key["program_expense_ratio"]["value"] is None
    assert "program_service_expenses" in metrics_by_key["program_expense_ratio"]["calculation_reason"]


def test_full_pipeline_ambiguous_route_skips_filing_fetch():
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
    # Filing retrieval must never run for an unverified identity.
    assert result.get("filing_status") is None
    assert result.get("financial_evidence") is None


def test_full_pipeline_not_found_route_skips_filing_fetch():
    provider = FakeProvider({"charity_name": "Totally Fictional Charity Name", "state": None, "ein": None})
    graph = build_graph(llm_provider=provider, propublica_client=FakeClient(candidates=[]))

    result = graph.invoke({"user_query": "Check Totally Fictional Charity Name"})

    assert result["status"] == "identity_not_found"
    assert result["identity_status"] == "not_found"
    assert result["selected_organization"] is None
    assert result.get("filing_status") is None


def test_ein_query_uses_get_organization_not_search():
    provider = FakeProvider({"charity_name": None, "state": None, "ein": None})
    client = FakeClient(by_ein=RED_CROSS, filings=[USABLE_FILING])
    graph = build_graph(llm_provider=provider, propublica_client=client)

    result = graph.invoke({"user_query": "Check EIN 53-0196605"})

    assert result["identity_status"] == "verified"
    assert result["selected_organization"]["ein"] == "53-0196605"
    assert result["financial_evidence_status"] == "available"


def test_state_preserves_user_query_and_reserved_fields_across_pipeline():
    provider = FakeProvider({"charity_name": "American National Red Cross", "state": "DC", "ein": None})
    graph = build_graph(
        llm_provider=provider,
        propublica_client=FakeClient(candidates=[RED_CROSS], filings=[USABLE_FILING]),
    )

    result = graph.invoke({"user_query": "Check American Red Cross in DC"})

    assert result["user_query"] == "Check American Red Cross in DC"
    # Fields reserved for Phase 5+ must never be fabricated by earlier nodes.
    assert result.get("organization") is None
    assert result.get("final_verdict") is None
    assert result.get("news_items") is None
    # Phase 3 legitimately populates `filings` now (previously reserved/unused).
    assert len(result["filings"]) == 1
    # Phase 4 legitimately populates `financial_metrics` now (previously reserved/unused).
    assert len(result["financial_metrics"]["metrics"]) == 8


def test_get_graph_is_cached():
    first = get_graph()
    second = get_graph()
    assert first is second
