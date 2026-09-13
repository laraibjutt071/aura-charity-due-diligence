"""Tests for Phase 11 MCP tool-call tracing (category L: LangSmith
integration).

Mirrors tests/test_observability_tracing.py's own fake-LangSmith harness
exactly (same fake `traceable`/`trace`/`tracing_context` shapes, verified
there against the real installed `langsmith` package) - `trace_mcp_call()`
reuses that exact same integration code path, so these tests confirm (1)
AURA's own MCP-specific metadata (tool_name, mcp_server, call_status,
retry_count, duration_ms) is correctly recorded and sanitized, and (2)
the MCP gateway still works correctly with LangSmith fully absent or
disabled - MCP never depends on observability being configured.
"""
import functools

import pytest

import app.observability.tracing as tracing_module
from app.core.config import get_settings
from app.mcp.gateway import MCPGateway
from app.mcp.schemas import SourceVerificationInput


def _clear_client_cache_if_possible() -> None:
    clear = getattr(tracing_module._cached_default_client, "cache_clear", None)
    if callable(clear):
        clear()


@pytest.fixture(autouse=True)
def _isolate_client_cache():
    _clear_client_cache_if_possible()
    yield
    _clear_client_cache_if_possible()


class _FakeRun:
    def __init__(self, name, run_type, metadata):
        self.name = name
        self.run_type = run_type
        self.metadata = metadata
        self.recorded_outputs = None


class FakeLangSmithRecorder:
    def __init__(self):
        self.runs: list[_FakeRun] = []

    def traceable(self, *, name, run_type="chain", metadata=None, process_inputs=None, process_outputs=None, client=None, **kwargs):
        def decorator(fn):
            @functools.wraps(fn)
            def wrapper(*args, **kwargs2):
                return fn(*args, **kwargs2)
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
    """Marker object only - never used for real network I/O."""


class _FakeNoopTracingContext:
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
def mcp_enabled_with_tracing(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("AURA_MCP_ENABLED", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGCHAIN_API_KEY", "lsv2_pt_fake_test_key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def mcp_enabled_no_tracing(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setenv("AURA_MCP_ENABLED", "true")
    monkeypatch.delenv("LANGCHAIN_TRACING_V2", raising=False)
    monkeypatch.delenv("LANGCHAIN_API_KEY", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


ALLOWED_INPUT = {"url": "https://projects.propublica.org/file.pdf", "label": "filing_document"}
DISALLOWED_INPUT = {"url": "https://evil.example.com/file.pdf", "label": "filing_document"}


def test_successful_call_produces_one_mcp_trace_run(fake_langsmith, mcp_enabled_with_tracing):
    MCPGateway.execute("verify_source_url", ALLOWED_INPUT)
    assert len(fake_langsmith.runs) == 1
    assert fake_langsmith.runs[0].name == "mcp:verify_source_url"
    assert fake_langsmith.runs[0].run_type == "tool"


def test_trace_metadata_includes_tool_and_server_name(fake_langsmith, mcp_enabled_with_tracing):
    MCPGateway.execute("verify_source_url", ALLOWED_INPUT)
    run = fake_langsmith.runs[0]
    assert run.metadata["tool_name"] == "verify_source_url"
    assert run.metadata["mcp_server"] == "aura-local-mcp-server"
    assert run.metadata["application"] == "AURA"


def test_trace_outcome_records_success_status(fake_langsmith, mcp_enabled_with_tracing):
    MCPGateway.execute("verify_source_url", ALLOWED_INPUT)
    outputs = fake_langsmith.runs[0].recorded_outputs
    assert outputs["call_status"] == "success"
    assert outputs["retry_count"] == 0
    assert outputs["output_status"] == "valid"


def test_trace_outcome_records_no_new_evidence_for_disallowed_domain(fake_langsmith, mcp_enabled_with_tracing):
    MCPGateway.execute("verify_source_url", DISALLOWED_INPUT)
    outputs = fake_langsmith.runs[0].recorded_outputs
    assert outputs["call_status"] == "no_new_evidence"


def test_no_duplicate_traces_for_a_single_tool_call(fake_langsmith, mcp_enabled_with_tracing):
    MCPGateway.execute("verify_source_url", ALLOWED_INPUT)
    assert len(fake_langsmith.runs) == 1


def test_mcp_works_correctly_with_tracing_disabled(mcp_enabled_no_tracing):
    """MCP must never depend on LangSmith - with tracing fully absent,
    the gateway still executes the real tool call and returns a valid
    result, using the graceful no-op trace wrapper."""
    result = MCPGateway.execute("verify_source_url", ALLOWED_INPUT)
    assert result.status == "success"
    assert result.output["allowed"] is True


def test_mcp_works_correctly_with_no_langsmith_client_available(mcp_enabled_with_tracing, monkeypatch):
    """Even with tracing env vars set, if the LangSmith client cannot be
    constructed, the gateway must still complete the tool call safely."""
    monkeypatch.setattr(tracing_module, "get_langsmith_client", lambda settings=None: None)
    tracing_module._cached_default_client.cache_clear()
    result = MCPGateway.execute("verify_source_url", ALLOWED_INPUT)
    assert result.status == "success"


def test_no_secrets_appear_in_recorded_trace_metadata(fake_langsmith, mcp_enabled_with_tracing, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-super-secret-value")
    get_settings.cache_clear()
    MCPGateway.execute("verify_source_url", ALLOWED_INPUT)
    for run in fake_langsmith.runs:
        assert "sk-ant-super-secret-value" not in str(run.metadata)
        assert "sk-ant-super-secret-value" not in str(run.recorded_outputs)
    get_settings.cache_clear()


def test_input_validation_error_produces_no_trace_run(fake_langsmith, mcp_enabled_with_tracing):
    """A raised MCPValidationError happens before the trace context is
    entered (input validation precedes execution) - no MCP tool call
    means no MCP trace run."""
    from app.core.errors import MCPValidationError

    with pytest.raises(MCPValidationError):
        MCPGateway.execute("verify_source_url", {"url": "not-a-url"})
    assert len(fake_langsmith.runs) == 0
