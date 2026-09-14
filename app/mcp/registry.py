"""Deterministic, closed tool registry for Phase 11 MCP integration.

This is the ONE place that decides which tool names AURA will ever
attempt to call. It is a plain Python dict literal - never populated
from an MCP server's own self-reported tool list, a user request, or
any other runtime-controllable source. `app/mcp/gateway.py` checks every
call against this registry before doing anything else; a tool name not
present here (or present but `enabled=False`) is rejected outright, with
no way for any caller - including a future retry-loop action or a
future API endpoint - to bypass this check.
"""
from app.mcp.schemas import MCPToolName, SourceVerificationInput, SourceVerificationOutput, ToolDescriptor

APPROVED_TOOLS: dict[MCPToolName, ToolDescriptor] = {
    "verify_source_url": ToolDescriptor(
        name="verify_source_url",
        server_name="aura-local-mcp-server",
        description=(
            "Independently verify that a URL already present in AURA's own evidence "
            "(e.g. a Form 990 filing's document_url) points to an approved, "
            "SSRF-safe evidence-source domain. Read-only - performs no data retrieval, "
            "only a security/provenance check."
        ),
        risk="read_only",
        enabled=True,
        input_schema=SourceVerificationInput,
        output_schema=SourceVerificationOutput,
    ),
    "verify_profile_url": ToolDescriptor(
        name="verify_profile_url",
        server_name="aura-local-mcp-server",
        description=(
            "Independently verify that an organization's public profile URL already "
            "present in AURA's own evidence (ProPublica's `profile_url`, which may "
            "point to Candid/GuideStar) belongs to an approved, SSRF-safe nonprofit-"
            "data-registry domain. Read-only - performs no data retrieval, only a "
            "security/provenance check, using its own separate domain allowlist "
            "(app/mcp/security.py::ALLOWED_PROFILE_DOMAINS)."
        ),
        risk="read_only",
        enabled=True,
        input_schema=SourceVerificationInput,
        output_schema=SourceVerificationOutput,
    ),
}


def get_tool_descriptor(tool_name: str) -> ToolDescriptor | None:
    """Return the registry entry for `tool_name`, or None if it is not
    an approved, enabled tool. Never raises on an unknown name - callers
    (app/mcp/gateway.py) turn `None` into an explicit
    `MCPToolNotAllowedError`, never a silent fallback."""
    descriptor = APPROVED_TOOLS.get(tool_name)  # type: ignore[arg-type]
    if descriptor is None or not descriptor.enabled:
        return None
    return descriptor


def list_public_tool_metadata() -> list[dict]:
    """Safe, public-facing metadata for every approved tool - suitable
    for GET /api/v1/mcp/tools and the Streamlit dashboard. Never
    includes anything about the underlying MCP transport/connection."""
    return [
        {
            "name": descriptor.name,
            "description": descriptor.description,
            "risk": descriptor.risk,
            "enabled": descriptor.enabled,
        }
        for descriptor in APPROVED_TOOLS.values()
    ]
