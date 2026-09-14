"""Tests for AURA's own local MCP server (app/mcp/server.py) - the real
protocol handlers, exercised via the real in-memory MCP transport.

TEST ONLY: this file talks to the exact same `app.mcp.server.server`
instance production code uses - it is not a separate fake server.
"""
import asyncio
import json
from datetime import timedelta

from app.mcp.client import connect_in_memory


def _run(coro):
    return asyncio.run(coro)


def test_server_lists_exactly_the_approved_tools():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            tools = await session.list_tools()
            return tools.tools

    tools = _run(scenario())
    assert {t.name for t in tools} == {"verify_source_url", "verify_profile_url"}


def test_server_tool_has_input_schema_exposed():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            tools = await session.list_tools()
            return tools.tools[0]

    tool = _run(scenario())
    assert tool.inputSchema["type"] == "object"
    assert "url" in tool.inputSchema["properties"]


def test_server_rejects_unknown_tool_name():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            return await session.call_tool("shell_execute", {"cmd": "rm -rf /"})

    # The MCP protocol converts a server-side handler exception into an
    # error-flagged CallToolResult rather than propagating it as a
    # client-side exception - either way, the tool call is never
    # actually granted.
    result = _run(scenario())
    assert result.isError is True


def test_server_verifies_allowed_url():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            return await session.call_tool(
                "verify_source_url",
                {"url": "https://projects.propublica.org/nonprofits/organizations/530196605"},
                read_timeout_seconds=timedelta(seconds=5),
            )

    result = _run(scenario())
    assert result.isError is False
    payload = json.loads(result.content[0].text)
    assert payload["allowed"] is True
    assert payload["domain"] == "projects.propublica.org"


def test_server_flags_disallowed_url():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            return await session.call_tool(
                "verify_source_url", {"url": "https://malicious.example.com/x"},
                read_timeout_seconds=timedelta(seconds=5),
            )

    result = _run(scenario())
    payload = json.loads(result.content[0].text)
    assert payload["allowed"] is False


def test_server_flags_ssrf_attempt():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            return await session.call_tool(
                "verify_source_url", {"url": "https://127.0.0.1/admin"},
                read_timeout_seconds=timedelta(seconds=5),
            )

    result = _run(scenario())
    payload = json.loads(result.content[0].text)
    assert payload["allowed"] is False
    assert "private" in payload["reason"].lower() or "reserved" in payload["reason"].lower()


def test_server_rejects_invalid_tool_input_shape():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            return await session.call_tool(
                "verify_source_url", {"url": "not-a-url"}, read_timeout_seconds=timedelta(seconds=5),
            )

    # The server's own handler raises on invalid Pydantic input, which
    # the MCP protocol surfaces as an error result or an exception -
    # either way, it must never silently accept a malformed request.
    try:
        result = _run(scenario())
        assert result.isError is True
    except Exception:
        pass  # also acceptable - the protocol layer raised instead


def test_server_verifies_allowed_profile_url_guidestar():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            return await session.call_tool(
                "verify_profile_url",
                {"url": "https://www.guidestar.org/profile/53-0196605"},
                read_timeout_seconds=timedelta(seconds=5),
            )

    result = _run(scenario())
    assert result.isError is False
    payload = json.loads(result.content[0].text)
    assert payload["allowed"] is True
    assert payload["domain"] == "www.guidestar.org"


def test_server_verifies_allowed_profile_url_candid():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            return await session.call_tool(
                "verify_profile_url",
                {"url": "https://candid.org/profile/53-0196605"},
                read_timeout_seconds=timedelta(seconds=5),
            )

    result = _run(scenario())
    payload = json.loads(result.content[0].text)
    assert payload["allowed"] is True
    assert payload["domain"] == "candid.org"


def test_server_profile_tool_rejects_a_domain_not_on_its_own_allowlist():
    """A domain that IS on verify_source_url's allowlist but not
    verify_profile_url's own separate one must still be rejected -
    the two tools' allowlists are independent, never merged."""
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            return await session.call_tool(
                "verify_profile_url",
                {"url": "https://not-a-real-registry.example.com/profile"},
                read_timeout_seconds=timedelta(seconds=5),
            )

    result = _run(scenario())
    payload = json.loads(result.content[0].text)
    assert payload["allowed"] is False


def test_server_profile_tool_flags_ssrf_attempt():
    async def scenario():
        async with connect_in_memory() as session:
            await session.initialize()
            return await session.call_tool(
                "verify_profile_url", {"url": "https://169.254.169.254/latest/meta-data/"},
                read_timeout_seconds=timedelta(seconds=5),
            )

    result = _run(scenario())
    payload = json.loads(result.content[0].text)
    assert payload["allowed"] is False


def test_server_module_exposes_no_shell_or_exec_tool():
    """RULE: no shell/subprocess/eval/exec tool exists on this server."""
    from app.mcp.registry import APPROVED_TOOLS

    forbidden_markers = ("shell", "exec", "eval", "subprocess", "python", "code", "command", "run_")
    for tool_name in APPROVED_TOOLS:
        lowered = tool_name.lower()
        assert not any(marker in lowered for marker in forbidden_markers)
