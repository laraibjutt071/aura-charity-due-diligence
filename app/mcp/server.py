"""AURA's own local MCP server - the only MCP server AURA ever talks to.

This is a genuine, protocol-compliant MCP server (built on the official
`mcp` SDK's low-level `Server` API) - not a third-party service, not a
mock. It is launched directly by AURA's own code (app/mcp/client.py),
never by a user-supplied command, and exposes exactly two read-only
tools, both sharing the same URL-verification logic
(`_verify_url_against_allowlist`) against two SEPARATE, independently
audited domain allowlists (app/mcp/security.py):
  - `verify_source_url`   - a filing document's `document_url`
  - `verify_profile_url`  - an organization's `profile_url` (Candid/GuideStar)

TEST ONLY note: `app/mcp/client.py`'s in-memory connection helper
(used by the bulk of this project's test suite) talks to this exact
same `Server` instance directly, in-process, via
`mcp.shared.memory.create_connected_server_and_client_session` -
proving the real MCP protocol end-to-end without spawning a subprocess.
The stdio-subprocess path (used for the one genuine "live" verification
in PHASE_11_REPORT.md) runs this same file as `python -m app.mcp.server`.

No shell execution, no filesystem access beyond this file's own code, no
arbitrary network fetch, no code evaluation. The only capability this
server has is: parse a URL, check it against a hardcoded domain
allowlist and SSRF protections (app/mcp/security.py), and report the
result. It cannot do anything else.
"""
import json

import mcp.types as types
from mcp.server.lowlevel import Server

from urllib.parse import urlparse

from app.core.errors import MCPSecurityError
from app.mcp.registry import APPROVED_TOOLS
from app.mcp.schemas import SourceVerificationInput, SourceVerificationOutput, utc_now_iso
from app.mcp.security import ALLOWED_PROFILE_DOMAINS, assert_url_is_safe

server: Server = Server(name="aura-local-mcp-server", version="1.0.0")


def _verify_url_against_allowlist(raw_arguments: dict, *, allowed_domains=None) -> SourceVerificationOutput:
    """Shared, deterministic, read-only logic for both URL-verification
    tools - never fetches the URL's content, only validates the URL
    itself against the given domain allowlist and SSRF protections.
    Intentionally pure/synchronous; the async handlers below wrap it.
    `allowed_domains=None` defers to `assert_url_is_safe()`'s own
    default (`ALLOWED_SOURCE_DOMAINS`, for `verify_source_url`).
    """
    parsed_input = SourceVerificationInput(**raw_arguments)
    kwargs = {"allowed_domains": allowed_domains} if allowed_domains is not None else {}

    try:
        assert_url_is_safe(parsed_input.url, **kwargs)
    except MCPSecurityError as exc:
        domain = urlparse(parsed_input.url).hostname or "unknown"
        return SourceVerificationOutput(
            url=parsed_input.url,
            domain=domain,
            allowed=False,
            reason=exc.log_detail or "blocked by security policy",
            checked_at=utc_now_iso(),
        )

    domain = urlparse(parsed_input.url).hostname or "unknown"
    return SourceVerificationOutput(
        url=parsed_input.url,
        domain=domain,
        allowed=True,
        reason="domain is on the approved evidence-source allowlist",
        checked_at=utc_now_iso(),
    )


def _verify_source_url(raw_arguments: dict) -> SourceVerificationOutput:
    return _verify_url_against_allowlist(raw_arguments)


def _verify_profile_url(raw_arguments: dict) -> SourceVerificationOutput:
    return _verify_url_against_allowlist(raw_arguments, allowed_domains=ALLOWED_PROFILE_DOMAINS)


@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name=descriptor.name,
            description=descriptor.description,
            inputSchema=descriptor.input_schema.model_json_schema(),
        )
        for descriptor in APPROVED_TOOLS.values()
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    # Defensive - the client (app/mcp/gateway.py) already checks the
    # registry before ever calling this, but the server enforces its own
    # allowlist independently rather than trusting the caller.
    if name not in APPROVED_TOOLS:
        raise ValueError(f"Unknown or unapproved tool: {name}")

    if name == "verify_source_url":
        result = _verify_source_url(arguments)
        return [types.TextContent(type="text", text=json.dumps(result.model_dump()))]

    if name == "verify_profile_url":
        result = _verify_profile_url(arguments)
        return [types.TextContent(type="text", text=json.dumps(result.model_dump()))]

    raise ValueError(f"Tool {name} is registered but has no implementation")


if __name__ == "__main__":
    # Standalone entry point for the genuine stdio-subprocess live
    # verification path: `python -m app.mcp.server`.
    import anyio
    from mcp.server.stdio import stdio_server

    async def _run() -> None:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())

    anyio.run(_run)
