"""Pydantic schemas for Phase 11 MCP tool integration.

Every MCP tool call's input and output is validated against a strict
schema here before it is trusted at all - MCP output is untrusted
external data (see app/mcp/gateway.py), never accepted as-is.
"""
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

# The one closed set of tool names AURA will ever call. Extending this
# list is the ONLY way to make a new tool callable - nothing in this
# project can invoke a tool name outside this set (see
# app/mcp/registry.py, which is keyed by this exact type).
MCPToolName = Literal["verify_source_url", "verify_profile_url"]

MCPRiskClassification = Literal["read_only"]

MCPCallStatus = Literal["success", "no_new_evidence", "failed", "blocked", "timeout"]


class SourceVerificationInput(BaseModel):
    """Input shared by both URL-verification tools (`verify_source_url`
    and `verify_profile_url`) - structurally identical (a URL plus a
    human-readable label), so one schema serves both rather than two
    near-duplicates. Which domain allowlist applies is decided by the
    TOOL NAME, not by this schema.

    `url` is always a URL already present in AURA's own evidence (e.g. a
    Form 990 filing's `document_url`, or a ProPublica-reported
    `profile_url`) - this tool never accepts a URL from free-text user
    input, only from already-verified application state. Enforced by the
    caller (app/services/investigation_actions.py), not by this schema
    alone - this schema only enforces basic shape/size.
    """

    url: str = Field(min_length=1, max_length=2048)
    label: str = Field(default="filing_document", min_length=1, max_length=64)

    @field_validator("url")
    @classmethod
    def validate_url_shape(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("url must be an https:// URL")
        return value


class SourceVerificationOutput(BaseModel):
    """Output of the `verify_source_url` tool - untrusted until this
    schema successfully validates it (see app/mcp/gateway.py)."""

    url: str
    domain: str
    allowed: bool
    reason: str
    checked_at: str


class ToolDescriptor(BaseModel):
    """Deterministic, Python-owned registry entry for one approved tool.

    Never constructed from MCP server data - see app/mcp/registry.py.
    """

    name: MCPToolName
    server_name: str
    description: str
    risk: MCPRiskClassification
    enabled: bool
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]

    model_config = {"arbitrary_types_allowed": True}


class MCPProvenance(BaseModel):
    """Safe, citable provenance for one successful MCP tool call -
    mirrors the shape of app/services/evidence_catalog.py's existing
    EvidenceReference fields so MCP evidence can flow through the exact
    same evidence-catalog mechanism (never a second evidence system)."""

    mcp_server: str
    tool_name: MCPToolName
    tool_call_id: Optional[str] = None
    retrieved_at: str
    source: str
    evidence_type: str = "source_verification"


class MCPToolCallResult(BaseModel):
    """The full, safe result of one gateway-mediated tool call - what
    app/services/investigation_actions.py actually receives."""

    tool_name: MCPToolName
    status: MCPCallStatus
    output: Optional[dict[str, Any]] = None
    provenance: Optional[MCPProvenance] = None
    error: Optional[str] = None
    duration_ms: Optional[int] = None
    retry_count: int = 0


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MCPToolMetadata(BaseModel):
    """Safe, public-facing description of one approved tool - exactly
    what app/mcp/registry.py::list_public_tool_metadata() returns, never
    the tool's actual Pydantic schema classes or server internals."""

    name: str
    description: str
    risk: str
    enabled: bool


class MCPHealthStatus(BaseModel):
    """Safe-to-expose summary of the current MCP configuration - never
    includes a server URL, credential, or anything beyond whether the
    integration is enabled and which tools are approved (mirrors
    app/observability/config.py::ObservabilityStatus's exact pattern)."""

    enabled: bool
    server_name: str = "aura-local-mcp-server"
    tools: list[MCPToolMetadata] = Field(default_factory=list)
