"""Phase 10: optional LangSmith observability for AURA's LangGraph pipeline.

Everything in this package is additive and non-authoritative - it
observes graph execution, never influences it (see tracing.py's module
docstring). AURA functions identically with this package fully disabled,
misconfigured, or (hypothetically) removed entirely.
"""
from app.observability.config import ObservabilityStatus, get_observability_status, is_tracing_enabled
from app.observability.tracing import trace_mcp_call, traceable_node, traced_investigation

__all__ = [
    "ObservabilityStatus",
    "get_observability_status",
    "is_tracing_enabled",
    "traceable_node",
    "traced_investigation",
    "trace_mcp_call",
]
