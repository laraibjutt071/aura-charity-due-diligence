"""Phase 11 MCP tool-integration API routes.

GET /api/v1/mcp/tools - the approved, public tool metadata only (name,
description, risk classification, enabled). Never an endpoint that
accepts an arbitrary tool name/arguments from a client - the only way to
execute an MCP tool is via app/mcp/gateway.py::MCPGateway.execute(),
called exclusively from app/services/investigation_actions.py as part of
the bounded investigation loop, never directly from an API request.
"""
from fastapi import APIRouter

from app.mcp.registry import list_public_tool_metadata
from app.mcp.schemas import MCPToolMetadata

router = APIRouter(prefix="/api/v1/mcp", tags=["mcp"])


@router.get("/tools", response_model=list[MCPToolMetadata])
async def list_mcp_tools() -> list[MCPToolMetadata]:
    return [MCPToolMetadata(**tool) for tool in list_public_tool_metadata()]
