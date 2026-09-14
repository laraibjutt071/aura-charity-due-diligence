"""Phase 10 LangSmith tracing for AURA's LangGraph nodes.

This module OBSERVES the graph; it never decides anything the graph does.
No function here can influence a verdict, a retry decision, an
investigation action, a financial metric, or an identity match - every
one of those remains exactly the deterministic Python (or, for the two
Claude calls, the existing `AnthropicProvider`) that Phases 2-8 already
implemented. `traceable_node()` wraps a node function transparently: it
calls the exact same function, with the exact same argument, exactly
once, and returns its exact return value unchanged - tracing is added
around that call, never inside it.

Every trace payload sent to LangSmith is built from a small, explicitly
curated set of already-public/derived fields (a status enum, a count, an
evidence_id, a verdict category, ...) - never the raw LangGraph state,
never a full filing/article/prompt, and never anything resembling
private chain-of-thought. `app/observability/sanitization.py` is applied
as a final defensive layer on top of that curation.

If LangSmith is not installed, not configured, unreachable, or itself
raises for any reason, every function in this module degrades to a
plain, untraced call - confirmed empirically (see PHASE_10_REPORT.md
"Graceful Degradation") that `langsmith.run_helpers.traceable` itself
already guarantees the wrapped function is called exactly once and its
real exceptions propagate normally, even when the LangSmith backend is
completely unreachable. This module adds one more defensive layer on
top of that guarantee for the parts fully under AURA's own control (the
metadata-extraction functions), never around the underlying node call
itself - so a bug in this module can never cause a node (and therefore
never a Claude call) to run twice.
"""
import functools
import logging
from typing import Any, Callable, Optional

from app.core.config import Settings, get_settings
from app.observability.config import is_tracing_enabled
from app.observability.sanitization import sanitize_metadata

logger = logging.getLogger("aura.observability")

_BASE_METADATA = {"application": "AURA", "phase": 10, "workflow": "charity_due_diligence"}


def _import_langsmith():
    """Import langsmith lazily and defensively.

    A broken or absent langsmith install must never prevent AURA's core
    investigation functionality from working (RULE 1) - only tracing.

    Also returns `tracing_context` (see `traced_investigation()`'s
    docstring): LangGraph's compiled graphs are themselves LangChain
    Runnables, so simply having `LANGCHAIN_TRACING_V2`/`LANGCHAIN_API_KEY`
    present as REAL process environment variables makes LangChain's own
    ambient auto-instrumentation trace every node's *raw, full* state
    automatically - entirely independent of this module's own
    `traceable_node()` wrapping. That would violate RULE 4 (never log
    full raw state). `tracing_context(enabled=False)` is LangChain's own
    supported mechanism for suppressing that ambient behavior for a code
    region; AURA wraps every real graph invocation in it (see
    `traced_investigation()`) and then uses its own explicit,
    `enabled=True` `@traceable` calls (which are not subject to that
    ambient suppression) to send only its own curated, sanitized metadata.
    This was verified empirically against the installed langsmith/
    langgraph versions before relying on it - see PHASE_10_REPORT.md.
    """
    try:
        from langsmith import Client
        from langsmith.run_helpers import traceable as ls_traceable
        from langsmith.run_helpers import trace as ls_trace
        from langsmith.run_helpers import tracing_context as ls_tracing_context
        return Client, ls_traceable, ls_trace, ls_tracing_context
    except Exception:
        logger.warning("Observability: langsmith is not importable; tracing disabled.")
        return None, None, None, None


def get_langsmith_client(settings: Optional[Settings] = None) -> Optional[Any]:
    """Build a LangSmith client from Settings, or None if tracing isn't
    enabled/configured. Never raises - any failure degrades to "tracing
    disabled for this process," never to an application error.
    """
    settings = settings or get_settings()
    if not is_tracing_enabled(settings):
        return None

    client_cls, _, _, _ = _import_langsmith()
    if client_cls is None:
        return None

    try:
        return client_cls(
            api_key=settings.langchain_api_key.get_secret_value(),
            api_url=settings.langchain_endpoint or None,
        )
    except Exception:
        logger.warning("Observability: failed to construct LangSmith client; tracing disabled.", exc_info=True)
        return None


@functools.lru_cache
def _cached_default_client() -> Optional[Any]:
    """Process-wide cached client for node-level tracing, mirroring the
    `_default_provider()`/`_default_client()` lazy-singleton pattern
    already used throughout app/agents/graph.py. Tests that need a fresh
    client (e.g. after changing settings) call `.cache_clear()`, exactly
    like every other cached factory in this project."""
    return get_langsmith_client()


def _count_evidence_refs(verdict: dict) -> int:
    total = 0
    for field in ("key_reasons", "positive_indicators", "concerns"):
        for item in verdict.get(field, []) or []:
            total += len(item.get("evidence_refs", []) or [])
    return total


def _safe_node_output_metadata(node_name: str, state_before: dict, output: Any) -> dict:
    """Curated, per-node-type safe metadata - never the raw state/output.

    Only reads fields that are themselves already application outputs
    (a status enum, a count, an evidence_id, a verdict category) - never
    free-text reasoning, never raw filing/article/prompt content.
    """
    if not isinstance(output, dict):
        return {"node": node_name}

    metadata: dict = {"node": node_name, "status": output.get("status")}

    if node_name == "charity_lookup" and "candidates" in output:
        metadata["candidate_count"] = len(output.get("candidates") or [])

    elif node_name == "resolve_identity":
        metadata["identity_status"] = output.get("identity_status")
        metadata["identity_confidence"] = output.get("identity_confidence")
        org = output.get("selected_organization")
        if org:
            # Public nonprofit-registry data (ProPublica), not a secret -
            # included here only, not repeated on every later node.
            metadata["organization_ein"] = org.get("ein")
            metadata["organization_name"] = org.get("name")

    elif node_name == "filing_fetch" and "filings" in output:
        metadata["filing_count"] = len(output.get("filings") or [])

    elif node_name == "filing_select":
        metadata["filing_status"] = output.get("filing_status")

    elif node_name == "filing_parse":
        metadata["financial_evidence_status"] = output.get("financial_evidence_status")

    elif node_name == "financial_health":
        metrics = (output.get("financial_metrics") or {}).get("metrics", [])
        metadata["metrics_status"] = output.get("financial_metrics_status")
        metadata["calculable_metrics"] = sum(1 for m in metrics if m.get("calculation_status") == "calculated")
        metadata["not_calculable_metrics"] = sum(1 for m in metrics if m.get("calculation_status") != "calculated")

    elif node_name == "news_investigation":
        investigation = output.get("news_investigation") or {}
        metadata["news_status"] = output.get("news_status")
        metadata["articles_found"] = investigation.get("articles_found")
        metadata["articles_relevant"] = investigation.get("articles_relevant")

    elif node_name == "evidence_critic":
        assessment = output.get("critic_assessment") or {}
        metadata["critic_status"] = output.get("critic_status")
        metadata["evidence_status"] = assessment.get("evidence_status")
        metadata["confidence"] = assessment.get("confidence")

    elif node_name == "retry_decision":
        action = output.get("selected_action") or {}
        metadata["retry_status"] = output.get("retry_status")
        metadata["retry_reason"] = output.get("retry_reason")
        metadata["retry_count"] = output.get("retry_count")
        metadata["selected_action"] = action.get("action_type")

    elif node_name == "investigation_action":
        result = output.get("last_action_result") or {}
        metadata["action_type"] = result.get("action_type")
        metadata["action_status"] = result.get("status")
        metadata["retry_count"] = output.get("retry_count")

    elif node_name == "final_assessment":
        verdict = output.get("final_verdict") or {}
        critic_assessment = state_before.get("critic_assessment") or {}
        metadata["final_assessment_status"] = output.get("final_assessment_status")
        metadata["verdict"] = verdict.get("verdict")
        metadata["confidence"] = verdict.get("confidence")
        metadata["evidence_reference_count"] = _count_evidence_refs(verdict)
        # Both signals are derived purely from data the application
        # already produced (Phase 8's `model` provenance stamp and the
        # Critic's own evidence_status) - never a new judgment made here.
        metadata["skipped_by_safety_gate"] = (
            output.get("final_assessment_status") == "completed" and verdict.get("model") is None
        )
        metadata["safety_override"] = critic_assessment.get("evidence_status") == "insufficient_evidence"

    return metadata


def _safe_node_input_metadata(node_name: str, state: dict) -> dict:
    """Minimal input summary - a node name and, once known, the
    investigation's identity, never the full state."""
    metadata: dict = {"node": node_name}
    org = (state or {}).get("selected_organization")
    if org:
        metadata["organization_ein"] = org.get("ein")
    return metadata


def traceable_node(node_name: str) -> Callable[[Callable], Callable]:
    """Wrap one LangGraph node function with LangSmith tracing.

    The wrapped function is ALWAYS called exactly once, with the exact
    same argument, and its exact return value is always what the caller
    receives - whether tracing is enabled, disabled, misconfigured, or
    fails at any point. See the module docstring for why this is safe.
    """

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(state):
            settings = get_settings()
            if not is_tracing_enabled(settings):
                return fn(state)

            # Every step of *setting up* tracing (fetching/constructing the
            # client, importing langsmith, wrapping `fn`) is defensively
            # guarded and falls back to a single, direct `fn(state)` call
            # on ANY failure. Once we have a `traced_fn`, it is invoked
            # exactly once, outside this try block, unguarded - so a bug
            # or outage anywhere in the tracing setup can never result in
            # `fn` (and therefore a Claude call, for evidence_critic/
            # final_assessment) running twice.
            try:
                client = _cached_default_client()
                if client is None:
                    return fn(state)

                _, ls_traceable, _, _ = _import_langsmith()
                if ls_traceable is None:
                    return fn(state)

                def process_inputs(_inputs: dict) -> dict:
                    return sanitize_metadata(_safe_node_input_metadata(node_name, state))

                def process_outputs(output: Any) -> dict:
                    return sanitize_metadata(_safe_node_output_metadata(node_name, state, output))

                traced_fn = ls_traceable(
                    name=node_name,
                    run_type="chain",
                    metadata=sanitize_metadata({**_BASE_METADATA, "node": node_name}),
                    process_inputs=process_inputs,
                    process_outputs=process_outputs,
                    client=client,
                    # Explicit, never subject to an ambient
                    # `tracing_context(enabled=False)` suppression - see
                    # `traced_investigation()` and this module's docstring
                    # for why that ambient suppression is deliberately
                    # active around every real graph invocation.
                    enabled=True,
                )(fn)
            except Exception:
                logger.warning("Observability: failed to set up tracing for node %s; running untraced.", node_name, exc_info=True)
                return fn(state)

            return traced_fn(state)

        return wrapper

    return decorator


class _NoopInvestigationTrace:
    """Returned when tracing is disabled/unavailable - every method is a
    safe no-op so callers never need an `if tracing_enabled` guard.

    Also responsible for suppressing LangChain's own AMBIENT auto-trace
    (see `_import_langsmith()`'s docstring) for the duration of the
    `with` block - this runs even when AURA's own tracing is disabled,
    since ambient `LANGCHAIN_TRACING_V2`/`LANGCHAIN_API_KEY` environment
    variables could in principle be set independently of AURA's own
    `Settings` (e.g. by some other tool sharing the same environment)."""

    def __init__(self, tracing_context_factory: Optional[Callable] = None):
        self._tracing_context_factory = tracing_context_factory
        self._suppress_cm: Any = None

    def set_outcome(self, **_fields: Any) -> None:
        return None

    def __enter__(self) -> "_NoopInvestigationTrace":
        if self._tracing_context_factory is not None:
            try:
                self._suppress_cm = self._tracing_context_factory(enabled=False)
                self._suppress_cm.__enter__()
            except Exception:
                self._suppress_cm = None
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        if self._suppress_cm is not None:
            try:
                self._suppress_cm.__exit__(*exc_info)
            except Exception:
                logger.warning("Observability: failed to close ambient-trace suppression context.", exc_info=True)
        return False


class _LangSmithInvestigationTrace:
    """Thin wrapper around `langsmith.run_helpers.trace`'s context manager,
    exposing only a safe `set_outcome(**fields)` method - callers never
    touch the underlying `RunTree` or its raw `.metadata`/`.end()` API
    directly, so they can never accidentally attach unsanitized data.

    Also suppresses LangChain's ambient auto-trace for the duration of
    the block (see `_NoopInvestigationTrace`) - AURA's own explicit,
    `enabled=True` trace (this class, and every `traceable_node()` call
    made inside it) is not subject to that suppression, verified
    empirically before relying on it (see PHASE_10_REPORT.md)."""

    def __init__(self, run_context: Any, tracing_context_factory: Optional[Callable] = None):
        self._run_context = run_context
        self._tracing_context_factory = tracing_context_factory
        self._suppress_cm: Any = None
        self._run = None

    def __enter__(self) -> "_LangSmithInvestigationTrace":
        if self._tracing_context_factory is not None:
            try:
                self._suppress_cm = self._tracing_context_factory(enabled=False)
                self._suppress_cm.__enter__()
            except Exception:
                self._suppress_cm = None
        try:
            self._run = self._run_context.__enter__()
        except Exception:
            logger.warning("Observability: failed to start investigation trace.", exc_info=True)
            self._run = None
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        try:
            self._run_context.__exit__(exc_type, exc, tb)
        except Exception:
            logger.warning("Observability: failed to close investigation trace.", exc_info=True)
        if self._suppress_cm is not None:
            try:
                self._suppress_cm.__exit__(exc_type, exc, tb)
            except Exception:
                logger.warning("Observability: failed to close ambient-trace suppression context.", exc_info=True)
        return False

    def set_outcome(self, **fields: Any) -> None:
        if self._run is None:
            return
        try:
            safe = sanitize_metadata(fields)
            self._run.metadata.update(safe)
            self._run.end(outputs=safe)
        except Exception:
            logger.warning("Observability: failed to record investigation outcome metadata.", exc_info=True)


def traced_investigation(name: str = "AURA Investigation", **metadata: Any):
    """Context manager for the top-level "one investigation" span.

    Every LangGraph node traced via `traceable_node()` that runs inside
    this `with` block automatically nests under this parent run (LangSmith
    propagates the active run via a contextvar) - producing exactly the
    "AURA Investigation -> node -> node -> ..." hierarchy described in
    PHASE_10_REPORT.md, with no extra wiring needed at each call site.

    This is also the ONLY place a real `graph.stream()`/`graph.invoke()`
    call should happen, precisely because entering this context manager
    also suppresses LangChain's own ambient auto-trace of the graph's raw
    state for its duration (see `_import_langsmith()`'s docstring) -
    regardless of whether AURA's own tracing ends up enabled below.

    Returns a no-op object when tracing is disabled/unavailable, so
    callers can always write `with traced_investigation(...) as t:` and
    `t.set_outcome(...)` unconditionally.
    """
    _, _, ls_trace, ls_tracing_context = _import_langsmith()

    settings = get_settings()
    if not is_tracing_enabled(settings):
        return _NoopInvestigationTrace(ls_tracing_context)

    client = _cached_default_client()
    if client is None:
        return _NoopInvestigationTrace(ls_tracing_context)

    if ls_trace is None:
        return _NoopInvestigationTrace(ls_tracing_context)

    try:
        run_context = ls_trace(
            name=name,
            run_type="chain",
            metadata=sanitize_metadata({**_BASE_METADATA, **metadata}),
            client=client,
            project_name=settings.langchain_project,
        )
        return _LangSmithInvestigationTrace(run_context, ls_tracing_context)
    except Exception:
        logger.warning("Observability: failed to start investigation trace; continuing untraced.", exc_info=True)
        return _NoopInvestigationTrace(ls_tracing_context)


def trace_mcp_call(tool_name: str, server_name: str):
    """Context manager for one Phase 11 MCP tool call span.

    Reuses the exact same LangSmith integration primitives as
    `traced_investigation()` (same client, same ambient-auto-trace
    suppression, same `_NoopInvestigationTrace`/`_LangSmithInvestigationTrace`
    wrappers exposing only a safe `set_outcome(**fields)` method) - this
    is the observability layer's own generic tracing machinery, called
    BY `app/mcp/gateway.py`, never MCP-specific logic living inside this
    module. When called from within an active `traced_investigation()`
    block, this span nests under it automatically; called standalone
    (e.g. a test), it is simply a root span.

    Never raises, never depends on LangSmith being configured (see
    `traced_investigation()`'s docstring for the full graceful-degradation
    contract, which applies identically here).
    """
    settings = get_settings()
    _, _, ls_trace, ls_tracing_context = _import_langsmith()

    if not is_tracing_enabled(settings) or ls_trace is None:
        return _NoopInvestigationTrace(ls_tracing_context)

    client = _cached_default_client()
    if client is None:
        return _NoopInvestigationTrace(ls_tracing_context)

    try:
        run_context = ls_trace(
            name=f"mcp:{tool_name}",
            run_type="tool",
            metadata=sanitize_metadata({**_BASE_METADATA, "tool_name": tool_name, "mcp_server": server_name}),
            client=client,
            project_name=settings.langchain_project,
        )
        return _LangSmithInvestigationTrace(run_context, ls_tracing_context)
    except Exception:
        logger.warning("Observability: failed to start MCP tool trace; continuing untraced.", exc_info=True)
        return _NoopInvestigationTrace(ls_tracing_context)
