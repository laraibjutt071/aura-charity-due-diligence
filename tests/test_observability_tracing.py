"""Tests for Phase 10 graph-node tracing (app/observability/tracing.py).

Uses a local, deterministic fake standing in for `langsmith.run_helpers`
(never a real network call - see PHASE_10_REPORT.md "Real LangSmith
Verification" for why a cloud test was not claimed). The fake faithfully
reproduces the real library's verified call shape: `process_inputs`
receives `{"state": <arg>}` and `process_outputs` receives the wrapped
function's raw return value - confirmed empirically against the actual
installed `langsmith` package before writing this fake (see this
session's investigation notes in PHASE_10_REPORT.md).

This proves AURA's own tracing-integration code (metadata curation,
sanitization, graceful degradation) is correct, independent of whether a
real LangSmith account is available.
"""
import functools

import pytest

import app.observability.tracing as tracing_module
from app.agents.graph import build_graph
from app.core.config import get_settings
from app.llm.provider import LLMConfigStatus, LLMConnectionStatus, LLMProvider, LLMResponse
import json


def _clear_client_cache_if_possible() -> None:
    clear = getattr(tracing_module._cached_default_client, "cache_clear", None)
    if callable(clear):
        clear()


@pytest.fixture(autouse=True)
def _isolate_client_cache():
    """Defensive, test-file-wide guarantee: no test may leak a cached
    LangSmith client (real or fake) into any other test. A REAL client
    accidentally constructed in one test previously left background
    worker threads retrying against the real LangSmith API long after
    pytest itself finished (see PHASE_10_REPORT.md "Known Limitations" /
    this session's own debugging notes) - this fixture, plus fixing the
    specific tests that caused it, prevents a recurrence. Defensive
    against `_cached_default_client` itself being monkeypatched to a
    plain (non-lru_cache) callable by an individual test."""
    _clear_client_cache_if_possible()
    yield
    _clear_client_cache_if_possible()


class _FakeRun:
    def __init__(self, name, run_type, metadata):
        self.name = name
        self.run_type = run_type
        self.metadata = metadata
        self.recorded_inputs = None
        self.recorded_outputs = None
        self.raised = None


class FakeLangSmithRecorder:
    """Faithful local double for `langsmith.run_helpers.traceable`/`trace`.

    Records one `_FakeRun` per traced call, with `process_inputs`/
    `process_outputs` invoked exactly as the real library does - so tests
    against this fake exercise AURA's real metadata-curation code, not a
    simplified stand-in for it.
    """

    def __init__(self):
        self.runs: list[_FakeRun] = []

    def traceable(self, *, name, run_type="chain", metadata=None, process_inputs=None, process_outputs=None, client=None, **kwargs):
        def decorator(fn):
            @functools.wraps(fn)
            def wrapper(*args, **kwargs2):
                run = _FakeRun(name, run_type, metadata)
                self.runs.append(run)
                if process_inputs:
                    try:
                        run.recorded_inputs = process_inputs({"state": args[0] if args else None})
                    except Exception as exc:
                        run.recorded_inputs = {"_process_inputs_error": str(exc)}
                try:
                    result = fn(*args, **kwargs2)
                except Exception as exc:
                    run.raised = exc
                    raise
                if process_outputs:
                    try:
                        run.recorded_outputs = process_outputs(result)
                    except Exception as exc:
                        run.recorded_outputs = {"_process_outputs_error": str(exc)}
                return result

            return wrapper

        return decorator

    def trace(self, *, name, run_type="chain", metadata=None, client=None, project_name=None, **kwargs):
        recorder = self

        class _FakeTraceContext:
            def __enter__(self_inner):
                run = _FakeRun(name, run_type, dict(metadata or {}))
                recorder.runs.append(run)
                self_inner.run = run

                class _RunHandle:
                    metadata = run.metadata

                    def end(self, outputs=None):
                        run.recorded_outputs = outputs

                self_inner.handle = _RunHandle()
                return self_inner.handle

            def __exit__(self_inner, *exc_info):
                return False

        return _FakeTraceContext()


class FakeClient:
    """Marker object only - the fake `traceable`/`trace` above never
    actually uses it to perform network I/O."""


class _FakeNoopTracingContext:
    """Stands in for `langsmith.run_helpers.tracing_context` - a no-op
    here since the fake `traceable`/`trace` above never consult ambient
    context anyway (they always fire, unconditionally)."""

    def __init__(self, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _fake_tracing_context(**kwargs):
    return _FakeNoopTracingContext(**kwargs)


@pytest.fixture
def fake_langsmith(monkeypatch):
    recorder = FakeLangSmithRecorder()
    monkeypatch.setattr(
        tracing_module, "_import_langsmith",
        lambda: (FakeClient, recorder.traceable, recorder.trace, _fake_tracing_context),
    )
    tracing_module._cached_default_client.cache_clear()
    monkeypatch.setattr(tracing_module, "get_langsmith_client", lambda settings=None: FakeClient())
    yield recorder
    tracing_module._cached_default_client.cache_clear()


@pytest.fixture
def tracing_enabled_settings(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGCHAIN_API_KEY", "lsv2_pt_fake_test_key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


INTAKE_PAYLOAD = {"charity_name": "American National Red Cross", "state": "DC", "ein": None}
RED_CROSS = {"ein": "53-0196605", "name": "American National Red Cross", "state": "DC", "city": "Washington", "classification": "501(c)(3)"}
USABLE_FILING = {
    "filing_id": "53-0196605-202306", "ein": "53-0196605", "tax_period": "202306", "filing_year": 2023,
    "form_type": "990", "form_type_code": 0, "document_url": "https://example.org/filing.pdf",
    "available": True, "freshness_status": "recent",
    "raw_metadata": {"totrevenue": 100, "totfuncexpns": 90, "totassetsend": 50, "totliabend": 10, "totnetassetend": 40, "totcntrbgfts": 20},
}


def _critic_payload(evidence_status):
    return {
        "evidence_status": evidence_status, "confidence": "high", "evidence_completeness": "complete",
        "source_quality": "strong", "freshness_assessment": "current", "identity_consistency": "strong",
        "conflicting_evidence": [], "key_findings": [], "evidence_gaps": [],
        "reasoning_summary": "This text must never reach any trace payload.",
        "recommended_next_investigation": [],
    }


def _final_verdict_payload(verdict="favorable"):
    return {
        "verdict": verdict, "confidence": "medium", "summary": "Secret-free summary text.",
        "key_reasons": [{"text": "x", "evidence_refs": ["ORG-001"]}], "positive_indicators": [],
        "concerns": [], "limitations": [], "unresolved_questions": [],
        "evidence_coverage": "partial", "investigated_sources": [], "investigation_attempts": 0,
    }


class ScenarioProvider(LLMProvider):
    def __init__(self, critic_payloads, final_verdict_payload, critic_error=None):
        self._critic_payloads = critic_payloads
        self._final_verdict_payload = final_verdict_payload
        self._critic_error = critic_error
        self.critic_call_count = 0

    def invoke(self, prompt, *, system=None):
        if system and "Final Assessment agent" in system:
            return LLMResponse(text=json.dumps(self._final_verdict_payload), model="fake-model")
        if system and "Evidence Critic" in system:
            if self._critic_error:
                raise self._critic_error
            index = min(self.critic_call_count, len(self._critic_payloads) - 1)
            self.critic_call_count += 1
            return LLMResponse(text=json.dumps(self._critic_payloads[index]), model="fake-model")
        return LLMResponse(text=json.dumps(INTAKE_PAYLOAD), model="fake-model")

    def check_configuration(self):
        return LLMConfigStatus(configured=True, model="fake-model", detail="fake")

    def check_connection(self):
        return LLMConnectionStatus(reachable=True, model="fake-model", detail="fake")


class FakeClientPP:
    def __init__(self, candidates=None, filings=None):
        self._candidates = candidates or []
        self._filings = filings if filings is not None else []

    def search_organizations(self, query, *, state=None, page=0):
        return self._candidates

    def get_organization(self, ein):
        return self._candidates[0] if self._candidates else None

    def get_organization_filings(self, ein):
        return (self._candidates[0] if self._candidates else None), self._filings


class FakeNewsClient:
    def __init__(self, articles=None, raise_error=None):
        self._articles = articles if articles is not None else []
        self._raise_error = raise_error

    def search(self, query, *, from_date, to_date, page_size=20):
        if self._raise_error:
            raise self._raise_error
        return self._articles


def _org_candidate(d):
    from app.schemas.charity import OrganizationCandidate
    return OrganizationCandidate(**d)


def _filing_record(d):
    from app.schemas.filing import FilingRecord
    return FilingRecord(**d)


def _run_graph(critic_payloads, final_verdict="favorable", filings=None, max_retries=0, critic_error=None):
    provider = ScenarioProvider(
        [_critic_payload(s) for s in critic_payloads], _final_verdict_payload(final_verdict), critic_error=critic_error,
    )
    pp_client = FakeClientPP(candidates=[_org_candidate(RED_CROSS)], filings=[_filing_record(f) for f in (filings or [])])
    graph = build_graph(
        llm_provider=provider, propublica_client=pp_client, news_client=FakeNewsClient(),
        max_investigation_retries=max_retries,
    )
    # Mirrors production (ui/streamlit_app.py::run_investigation() wraps
    # its graph.stream() call in traced_investigation()): suppress
    # LangChain's own AMBIENT auto-trace of the compiled graph's raw
    # state, which is a completely separate mechanism from this project's
    # own app.observability.tracing module and is NOT prevented by
    # patching that module alone (verified empirically this session - see
    # PHASE_10_REPORT.md). Only this project's own curated,
    # `enabled=True` traces (recorded via the `fake_langsmith`/real
    # LangSmith calls under test) should ever fire.
    from langsmith.run_helpers import tracing_context

    with tracing_context(enabled=False):
        result = graph.invoke({"user_query": "Check American Red Cross in DC"})
    return result, provider


# --- D. Graph trace structure ---

def test_every_real_node_produces_a_trace_run(fake_langsmith, tracing_enabled_settings):
    _run_graph(["sufficient"], filings=[USABLE_FILING])
    traced_names = {run.name for run in fake_langsmith.runs}
    assert traced_names == {
        "intake", "charity_lookup", "resolve_identity", "filing_fetch", "filing_select",
        "filing_parse", "financial_health", "news_investigation", "evidence_critic",
        "retry_decision", "final_assessment",
    }


def test_no_invented_node_names_appear(fake_langsmith, tracing_enabled_settings):
    _run_graph(["sufficient"], filings=[USABLE_FILING])
    known_nodes = {
        "intake", "charity_lookup", "resolve_identity", "filing_fetch", "filing_select",
        "filing_parse", "financial_health", "news_investigation", "evidence_critic",
        "retry_decision", "investigation_action", "final_assessment",
    }
    for run in fake_langsmith.runs:
        assert run.name in known_nodes


def test_trace_run_metadata_includes_phase_and_application(fake_langsmith, tracing_enabled_settings):
    _run_graph(["sufficient"], filings=[USABLE_FILING])
    run = next(r for r in fake_langsmith.runs if r.name == "financial_health")
    assert run.metadata["application"] == "AURA"
    assert run.metadata["phase"] == 10


def test_no_raw_state_reaches_trace_payload(fake_langsmith, tracing_enabled_settings):
    """RULE 4: never the entire LangGraph state - only curated fields."""
    _run_graph(["sufficient"], filings=[USABLE_FILING])
    for run in fake_langsmith.runs:
        if run.recorded_outputs:
            # A raw state dict would include dozens of keys (errors,
            # retry_errors, filing_errors, news_search_metadata, ...);
            # curated metadata never does.
            assert len(run.recorded_outputs) < 10


def test_no_reasoning_summary_text_reaches_trace_payload(fake_langsmith, tracing_enabled_settings):
    """RULE 5: no private chain-of-thought / free-text reasoning."""
    _run_graph(["needs_more_evidence", "sufficient"], filings=[], max_retries=1)
    for run in fake_langsmith.runs:
        payload = str(run.recorded_inputs) + str(run.recorded_outputs)
        assert "This text must never reach any trace payload" not in payload


# --- E. Retry trace ---

def test_no_retry_trace_shows_sufficient_evidence(fake_langsmith, tracing_enabled_settings):
    _run_graph(["sufficient"], filings=[USABLE_FILING])
    retry_run = next(r for r in fake_langsmith.runs if r.name == "retry_decision")
    assert retry_run.recorded_outputs["retry_status"] == "completed"
    assert retry_run.recorded_outputs["retry_count"] == 0


def test_one_retry_trace_shows_selected_action(fake_langsmith, tracing_enabled_settings):
    _run_graph(["needs_more_evidence", "sufficient"], filings=[], max_retries=1)
    retry_runs = [r for r in fake_langsmith.runs if r.name == "retry_decision"]
    assert len(retry_runs) == 2
    assert retry_runs[0].recorded_outputs["selected_action"] in (
        "fetch_additional_filing", "broaden_news_search", "verify_identity_context", "search_recent_news",
    )
    assert retry_runs[1].recorded_outputs["retry_status"] == "completed"


def test_max_retry_termination_trace(fake_langsmith, tracing_enabled_settings):
    _run_graph(["needs_more_evidence"], filings=[], max_retries=1)
    retry_runs = [r for r in fake_langsmith.runs if r.name == "retry_decision"]
    assert retry_runs[-1].recorded_outputs["retry_status"] == "max_retries_reached"


def test_investigation_action_trace_records_action_and_status(fake_langsmith, tracing_enabled_settings):
    _run_graph(["needs_more_evidence", "sufficient"], filings=[], max_retries=1)
    action_run = next(r for r in fake_langsmith.runs if r.name == "investigation_action")
    assert action_run.recorded_outputs["action_type"] is not None
    assert action_run.recorded_outputs["action_status"] in ("executed", "no_new_evidence", "failed", "skipped")


def test_critic_unavailable_trace_shows_unavailable_status(fake_langsmith, tracing_enabled_settings):
    from app.core.errors import LLMAuthenticationError

    _run_graph(["sufficient"], filings=[USABLE_FILING], critic_error=LLMAuthenticationError())
    critic_run = next(r for r in fake_langsmith.runs if r.name == "evidence_critic")
    assert critic_run.recorded_outputs["critic_status"] == "unavailable"


# --- F. Final assessment trace ---

def test_final_assessment_trace_executed_once(fake_langsmith, tracing_enabled_settings):
    _run_graph(["sufficient"], filings=[USABLE_FILING])
    final_runs = [r for r in fake_langsmith.runs if r.name == "final_assessment"]
    assert len(final_runs) == 1
    assert final_runs[0].recorded_outputs["verdict"] == "favorable"


def test_final_assessment_trace_shows_skipped_by_safety_gate(fake_langsmith, tracing_enabled_settings):
    from app.core.errors import LLMAuthenticationError

    result, provider = _run_graph(["sufficient"], filings=[USABLE_FILING], critic_error=LLMAuthenticationError())
    final_run = next(r for r in fake_langsmith.runs if r.name == "final_assessment")
    assert final_run.recorded_outputs["skipped_by_safety_gate"] is True
    assert result["final_verdict"]["verdict"] == "insufficient_evidence"


def test_final_assessment_trace_shows_safety_override(fake_langsmith, tracing_enabled_settings):
    result, _ = _run_graph(["insufficient_evidence"], filings=[], max_retries=0)
    final_run = next(r for r in fake_langsmith.runs if r.name == "final_assessment")
    assert final_run.recorded_outputs["safety_override"] is True
    assert result["final_verdict"]["verdict"] == "insufficient_evidence"


def test_final_assessment_evidence_reference_count_reflects_real_refs(fake_langsmith, tracing_enabled_settings):
    _run_graph(["sufficient"], filings=[USABLE_FILING])
    final_run = next(r for r in fake_langsmith.runs if r.name == "final_assessment")
    assert final_run.recorded_outputs["evidence_reference_count"] == 1


def test_no_duplicate_claude_calls_with_tracing_enabled(fake_langsmith, tracing_enabled_settings):
    """RULE 6: tracing must never cause an additional Claude call."""
    result, provider = _run_graph(["sufficient"], filings=[USABLE_FILING])
    # Exactly one critic call (evidence is immediately sufficient) and one
    # final assessment call (verdict has a real model, not None).
    assert provider.critic_call_count == 1
    assert result["final_verdict"]["model"] == "fake-model"


# --- G. Refresh safety with tracing enabled ---

def test_refresh_safety_holds_with_tracing_enabled(fake_langsmith, tracing_enabled_settings, monkeypatch):
    import app.agents.graph as graph_module
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    provider = ScenarioProvider([_critic_payload("sufficient")], _final_verdict_payload("favorable"))
    pp_client = FakeClientPP(candidates=[_org_candidate(RED_CROSS)], filings=[_filing_record(USABLE_FILING)])
    real_graph = build_graph(llm_provider=provider, propublica_client=pp_client, news_client=FakeNewsClient())
    monkeypatch.setattr(graph_module, "get_graph", lambda: real_graph)

    app_path = Path(__file__).resolve().parent.parent / "ui" / "streamlit_app.py"
    at = AppTest.from_file(str(app_path))
    at.run(timeout=30)
    at.text_input(key="aura_query_input").set_value("Check American Red Cross in DC")
    at.button(key="aura_start_investigation").click().run(timeout=30)

    assert not at.exception
    assert provider.critic_call_count == 1

    for _ in range(3):
        at.run(timeout=30)
        assert not at.exception
    assert provider.critic_call_count == 1, "tracing must never cause the investigation to re-run on rerender"


# --- H. Secret leakage in trace payloads ---

def test_secrets_never_appear_in_any_recorded_trace_payload(fake_langsmith, tracing_enabled_settings):
    _run_graph(["needs_more_evidence", "sufficient"], filings=[], max_retries=1)
    forbidden = ["sk-ant-test-key", "lsv2_pt_fake_test_key"]
    for run in fake_langsmith.runs:
        payload = str(run.recorded_inputs) + str(run.recorded_outputs) + str(run.metadata)
        for secret in forbidden:
            assert secret not in payload


# --- I. Error handling / graceful degradation ---

def test_broken_langsmith_import_falls_back_to_untraced_execution(monkeypatch, tracing_enabled_settings):
    # Deliberately NOT the `fake_langsmith` fixture: this test isolates
    # the "_import_langsmith() itself is broken" branch specifically, so
    # `get_langsmith_client` is stubbed to a harmless marker object
    # (never a REAL `langsmith.Client`, which would spin up a real
    # background thread against the real API - exactly the mistake this
    # test originally made before being fixed during this session).
    monkeypatch.setattr(tracing_module, "get_langsmith_client", lambda settings=None: object())
    monkeypatch.setattr(tracing_module, "_import_langsmith", lambda: (None, None, None, None))
    tracing_module._cached_default_client.cache_clear()

    result, provider = _run_graph(["sufficient"], filings=[USABLE_FILING])
    assert result["final_verdict"]["verdict"] == "favorable"
    assert provider.critic_call_count == 1
    tracing_module._cached_default_client.cache_clear()


def test_cached_client_lookup_failure_falls_back_to_untraced_execution(monkeypatch, tracing_enabled_settings):
    """Even if the tracing setup phase itself raises (simulating a truly
    broken client factory, not just an unreachable network), the node
    must still execute exactly once and return its real result - RULE 1
    and RULE 6 both hold even in this worst case."""
    monkeypatch.setattr(
        tracing_module, "_cached_default_client",
        lambda: (_ for _ in ()).throw(RuntimeError("simulated broken client factory")),
    )

    result, provider = _run_graph(["sufficient"], filings=[USABLE_FILING])
    assert result["final_verdict"]["verdict"] == "favorable"
    assert provider.critic_call_count == 1


def test_process_outputs_bug_does_not_prevent_node_execution(fake_langsmith, tracing_enabled_settings, monkeypatch):
    """A bug in AURA's own metadata-extraction code must never block or
    duplicate the underlying node call - the real langsmith library
    already guarantees this (verified empirically before writing this
    fake); this test locks in that the fake reproduces the same contract
    AURA's code relies on."""
    monkeypatch.setattr(
        tracing_module, "_safe_node_output_metadata",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("bug in metadata extraction")),
    )

    result, provider = _run_graph(["sufficient"], filings=[USABLE_FILING])
    assert result["final_verdict"]["verdict"] == "favorable"
    assert provider.critic_call_count == 1
