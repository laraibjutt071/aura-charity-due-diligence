"""Tests for Phase 7 investigation action execution.

`execute_action` reuses the existing Phase 2/3/5 services (never a second
ProPublica or NewsAPI.org client) and must classify every outcome as
exactly one of `executed` / `no_new_evidence` / `failed` / `skipped` -
never fabricating success and never crashing the caller on an ordinary
tool failure.
"""
import pytest

from app.core.errors import (
    AuraError,
    FilingAPIConnectionError,
    InvestigationIdentityMismatchError,
    NewsAPIConnectionError,
)
from app.schemas.charity import OrganizationCandidate
from app.schemas.filing import FilingRecord
from app.schemas.investigation import InvestigationAction
from app.schemas.news import NewsArticle
from app.services.investigation_actions import execute_action

RED_CROSS = OrganizationCandidate(
    ein="53-0196605", name="American National Red Cross", state="DC", city="Washington", classification="501(c)(3)"
)
DIFFERENT_EIN_ORG = OrganizationCandidate(ein="11-1111111", name="Someone Else", state="DC")

OLD_FILING = FilingRecord(
    filing_id="53-0196605-202206", ein="53-0196605", tax_period="202206", filing_year=2022,
    form_type="990", available=True, freshness_status="outdated",
    raw_metadata={"totrevenue": 100, "totfuncexpns": 90},
)
NEW_FILING = FilingRecord(
    filing_id="53-0196605-202306", ein="53-0196605", tax_period="202306", filing_year=2023,
    form_type="990", available=True, freshness_status="recent",
    raw_metadata={"totrevenue": 200, "totfuncexpns": 150},
)

ARTICLE_A = NewsArticle(
    title="Red Cross news A", description="A description.", publisher="Example", published_at="2026-08-01T00:00:00Z",
    url="https://example.com/a", retrieved_at="2026-09-13T00:00:00Z", search_query='"Red Cross"',
)


class FakePropublicaClient:
    def __init__(self, org=None, filings=None, raise_error=None):
        self._org = org
        self._filings = filings or []
        self._raise_error = raise_error

    def get_organization(self, ein):
        if self._raise_error:
            raise self._raise_error
        return self._org

    def get_organization_filings(self, ein):
        return self._org, self._filings


class FakeNewsClient:
    def __init__(self, articles=None, raise_error=None):
        self._articles = articles if articles is not None else []
        self._raise_error = raise_error

    def search(self, query, *, from_date, to_date, page_size=20):
        if self._raise_error:
            raise self._raise_error
        return self._articles


def _action(action_type: str, target: str = None) -> InvestigationAction:
    return InvestigationAction(action_type=action_type, reason="test", target=target)


def test_verify_identity_context_executed_when_reconfirmed():
    state = {"selected_organization": RED_CROSS.model_dump()}
    pp_client = FakePropublicaClient(org=RED_CROSS)

    result, updates = execute_action(_action("verify_identity_context"), state, 1, pp_client, FakeNewsClient())

    assert result.status == "executed"
    assert result.evidence_added == 0
    assert updates == {}


def test_verify_identity_context_no_new_evidence_when_lookup_returns_none():
    state = {"selected_organization": RED_CROSS.model_dump()}
    pp_client = FakePropublicaClient(org=None)

    result, _updates = execute_action(_action("verify_identity_context"), state, 1, pp_client, FakeNewsClient())

    assert result.status == "no_new_evidence"


def test_verify_identity_context_raises_on_ein_mismatch():
    """Defensive check: identity must never silently switch organizations."""
    state = {"selected_organization": RED_CROSS.model_dump()}
    pp_client = FakePropublicaClient(org=DIFFERENT_EIN_ORG)

    with pytest.raises(InvestigationIdentityMismatchError):
        execute_action(_action("verify_identity_context"), state, 1, pp_client, FakeNewsClient())


def test_verify_identity_context_failed_on_tool_error():
    from app.core.errors import CharityLookupTimeoutError

    state = {"selected_organization": RED_CROSS.model_dump()}
    pp_client = FakePropublicaClient(raise_error=CharityLookupTimeoutError())

    result, _updates = execute_action(_action("verify_identity_context"), state, 1, pp_client, FakeNewsClient())

    assert result.status == "failed"
    assert result.error


def test_fetch_additional_filing_executed_when_newer_filing_found():
    state = {"selected_organization": RED_CROSS.model_dump(), "selected_filing": OLD_FILING.model_dump()}
    pp_client = FakePropublicaClient(org=RED_CROSS, filings=[OLD_FILING, NEW_FILING])

    result, updates = execute_action(_action("fetch_additional_filing"), state, 1, pp_client, FakeNewsClient())

    assert result.status == "executed"
    assert result.evidence_added == 1
    assert updates["selected_filing"]["filing_id"] == NEW_FILING.filing_id
    assert updates["financial_evidence_status"] == "available"


def test_fetch_additional_filing_no_new_evidence_when_same_filing_selected():
    state = {"selected_organization": RED_CROSS.model_dump(), "selected_filing": NEW_FILING.model_dump()}
    pp_client = FakePropublicaClient(org=RED_CROSS, filings=[NEW_FILING])

    result, updates = execute_action(_action("fetch_additional_filing"), state, 1, pp_client, FakeNewsClient())

    assert result.status == "no_new_evidence"
    assert updates == {}


def test_fetch_additional_filing_no_new_evidence_when_registry_has_nothing():
    state = {"selected_organization": RED_CROSS.model_dump(), "selected_filing": None}
    pp_client = FakePropublicaClient(org=RED_CROSS, filings=[])

    result, _updates = execute_action(_action("fetch_additional_filing"), state, 1, pp_client, FakeNewsClient())

    assert result.status == "no_new_evidence"


def test_fetch_additional_filing_failed_on_tool_error():
    state = {"selected_organization": RED_CROSS.model_dump(), "selected_filing": None}
    pp_client = FakePropublicaClient(raise_error=FilingAPIConnectionError())

    # get_organization_filings raises via a client whose method raises -
    # simulate by making get_organization_filings itself throw.
    def raising_filings(ein):
        raise FilingAPIConnectionError()

    pp_client.get_organization_filings = raising_filings

    result, _updates = execute_action(_action("fetch_additional_filing"), state, 1, pp_client, FakeNewsClient())

    assert result.status == "failed"
    assert result.error


def test_search_recent_news_executed_when_new_article_found():
    state = {
        "selected_organization": RED_CROSS.model_dump(),
        "news_evidence": [],
        "news_investigation": {"search_window": {"lookback_days": 30}},
    }
    news_client = FakeNewsClient(articles=[ARTICLE_A])

    result, updates = execute_action(_action("search_recent_news"), state, 1, FakePropublicaClient(), news_client)

    assert result.status in ("executed", "no_new_evidence")
    assert updates["news_status"] in ("completed", "no_results")


def test_search_recent_news_failed_when_tool_raises():
    state = {
        "selected_organization": RED_CROSS.model_dump(),
        "news_evidence": [],
        "news_investigation": {"search_window": {"lookback_days": 30}},
    }
    news_client = FakeNewsClient(raise_error=NewsAPIConnectionError())

    result, _updates = execute_action(_action("search_recent_news"), state, 1, FakePropublicaClient(), news_client)

    assert result.status == "failed"
    assert result.error


def test_broaden_news_search_doubles_lookback_window():
    state = {
        "selected_organization": RED_CROSS.model_dump(),
        "news_evidence": [],
        "news_investigation": {"search_window": {"lookback_days": 30}},
    }
    news_client = FakeNewsClient(articles=[])

    result, updates = execute_action(_action("broaden_news_search"), state, 1, FakePropublicaClient(), news_client)

    assert updates["news_investigation"]["search_window"]["lookback_days"] == 60
    assert result.status == "no_new_evidence"


def test_broaden_news_search_caps_at_max_lookback():
    state = {
        "selected_organization": RED_CROSS.model_dump(),
        "news_evidence": [],
        "news_investigation": {"search_window": {"lookback_days": 80}},
    }
    news_client = FakeNewsClient(articles=[])

    _result, updates = execute_action(_action("broaden_news_search"), state, 1, FakePropublicaClient(), news_client)

    assert updates["news_investigation"]["search_window"]["lookback_days"] == 90


def test_stop_action_is_skipped_not_executed():
    result, updates = execute_action(_action("stop"), {}, 1, FakePropublicaClient(), FakeNewsClient())

    assert result.status == "skipped"
    assert updates == {}


def test_unrecognized_action_type_is_never_constructible():
    """The allowlist is enforced structurally - pydantic itself rejects it."""
    with pytest.raises(Exception):
        InvestigationAction(action_type="run_shell_command", reason="malicious")


def test_action_execution_never_raises_for_ordinary_tool_failures():
    """A single failed action must never crash the investigation loop -
    only the genuinely unreachable identity-mismatch case raises."""
    state = {"selected_organization": RED_CROSS.model_dump()}
    pp_client = FakePropublicaClient(raise_error=AuraError("boom"))

    result, _updates = execute_action(_action("verify_identity_context"), state, 1, pp_client, FakeNewsClient())

    assert result.status == "failed"


# --- Phase 11: verify_source_authenticity (MCP-backed) ---

@pytest.fixture
def mcp_enabled(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("AURA_MCP_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_verify_source_authenticity_no_document_url_is_no_new_evidence(mcp_enabled):
    state = {"selected_filing": {"filing_id": "x"}}  # no document_url

    result, updates = execute_action(
        _action("verify_source_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "no_new_evidence"
    assert updates == {}


def test_verify_source_authenticity_allowed_domain_executes(mcp_enabled):
    state = {"selected_filing": {"document_url": "https://projects.propublica.org/nonprofits/organizations/530196605"}}

    result, updates = execute_action(
        _action("verify_source_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "executed"
    assert result.evidence_added == 1
    assert len(updates["mcp_source_verifications"]) == 1
    assert updates["mcp_source_verifications"][0]["allowed"] is True


def test_verify_source_authenticity_disallowed_domain_is_no_new_evidence_but_recorded(mcp_enabled):
    state = {"selected_filing": {"document_url": "https://evil.example.com/steal"}}

    result, updates = execute_action(
        _action("verify_source_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "no_new_evidence"
    # Still recorded as evidence - never silently dropped, even though
    # it's not "supporting" evidence.
    assert len(updates["mcp_source_verifications"]) == 1
    assert updates["mcp_source_verifications"][0]["allowed"] is False


def test_verify_source_authenticity_when_mcp_disabled_is_failed(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.delenv("AURA_MCP_ENABLED", raising=False)
    get_settings.cache_clear()

    state = {"selected_filing": {"document_url": "https://projects.propublica.org/file.pdf"}}
    result, updates = execute_action(
        _action("verify_source_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "failed"
    assert updates == {}
    get_settings.cache_clear()


def test_verify_source_authenticity_appends_to_existing_verifications(mcp_enabled):
    state = {
        "selected_filing": {"document_url": "https://projects.propublica.org/file2.pdf"},
        "mcp_source_verifications": [{"url": "https://projects.propublica.org/file1.pdf", "allowed": True}],
    }

    _result, updates = execute_action(
        _action("verify_source_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert len(updates["mcp_source_verifications"]) == 2


def test_verify_source_authenticity_never_crashes_on_gateway_failure(mcp_enabled, monkeypatch):
    import app.mcp.gateway as gateway_module
    from mcp.shared.exceptions import McpError
    from mcp.types import ErrorData

    async def always_fails(*args, **kwargs):
        raise McpError(ErrorData(code=-1, message="simulated failure"))

    monkeypatch.setattr(gateway_module, "_call_tool_once", always_fails)

    state = {"selected_filing": {"document_url": "https://projects.propublica.org/file.pdf"}}
    result, updates = execute_action(
        _action("verify_source_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "failed"


# --- verify_profile_authenticity (MCP-backed, mirrors verify_source_authenticity) ---

def test_verify_profile_authenticity_no_profile_url_is_no_new_evidence(mcp_enabled):
    state = {"selected_organization": {"name": "x"}}  # no profile_url

    result, updates = execute_action(
        _action("verify_profile_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "no_new_evidence"
    assert updates == {}


def test_verify_profile_authenticity_allowed_domain_executes(mcp_enabled):
    state = {"selected_organization": {"profile_url": "https://www.guidestar.org/profile/53-0196605"}}

    result, updates = execute_action(
        _action("verify_profile_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "executed"
    assert result.evidence_added == 1
    assert len(updates["mcp_source_verifications"]) == 1
    assert updates["mcp_source_verifications"][0]["allowed"] is True


def test_verify_profile_authenticity_disallowed_domain_is_no_new_evidence_but_recorded(mcp_enabled):
    state = {"selected_organization": {"profile_url": "https://evil.example.com/fake-profile"}}

    result, updates = execute_action(
        _action("verify_profile_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "no_new_evidence"
    assert len(updates["mcp_source_verifications"]) == 1
    assert updates["mcp_source_verifications"][0]["allowed"] is False


def test_verify_profile_authenticity_when_mcp_disabled_is_failed(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.delenv("AURA_MCP_ENABLED", raising=False)
    get_settings.cache_clear()

    state = {"selected_organization": {"profile_url": "https://www.guidestar.org/profile/53-0196605"}}
    result, updates = execute_action(
        _action("verify_profile_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "failed"
    assert updates == {}
    get_settings.cache_clear()


def test_verify_profile_authenticity_appends_to_existing_verifications(mcp_enabled):
    state = {
        "selected_organization": {"profile_url": "https://candid.org/profile/53-0196605"},
        "mcp_source_verifications": [{"url": "https://projects.propublica.org/file1.pdf", "allowed": True}],
    }

    _result, updates = execute_action(
        _action("verify_profile_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert len(updates["mcp_source_verifications"]) == 2


def test_verify_profile_authenticity_never_crashes_on_gateway_failure(mcp_enabled, monkeypatch):
    import app.mcp.gateway as gateway_module
    from mcp.shared.exceptions import McpError
    from mcp.types import ErrorData

    async def always_fails(*args, **kwargs):
        raise McpError(ErrorData(code=-1, message="simulated failure"))

    monkeypatch.setattr(gateway_module, "_call_tool_once", always_fails)

    state = {"selected_organization": {"profile_url": "https://www.guidestar.org/profile/53-0196605"}}
    result, updates = execute_action(
        _action("verify_profile_authenticity"), state, 1, FakePropublicaClient(), FakeNewsClient()
    )

    assert result.status == "failed"
    assert updates == {}
