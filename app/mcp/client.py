"""Async MCP client connection helpers for Phase 11.

Two connection modes, both speaking the identical MCP protocol to the
identical server code (app/mcp/server.py) - AURA never talks to any
other MCP server:

  - **in-memory** (default; used by `app/mcp/gateway.py` and the bulk of
    this project's automated tests): connects directly to AURA's own
    in-process `app.mcp.server.server` instance via the official SDK's
    `mcp.shared.memory.create_connected_server_and_client_session` -
    genuine MCP protocol messages exchanged over in-memory streams, with
    zero subprocess/network overhead. This is not a mock transport - it
    is the same SDK-provided mechanism used for testing any MCP server.
  - **stdio** (used only for the one genuine "live" verification
    described in PHASE_11_REPORT.md): launches
    `python -m app.mcp.server` as a real, separate child process. The
    command line (`sys.executable -m app.mcp.server`) is a fixed
    constant baked into this file - never influenced by user input, a
    request body, or any runtime-controllable configuration.
"""
import sys
from contextlib import asynccontextmanager
from typing import AsyncIterator

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.shared.memory import create_connected_server_and_client_session

from app.mcp.server import server as _local_server


@asynccontextmanager
async def connect_in_memory() -> AsyncIterator[ClientSession]:
    """Connect to AURA's own local MCP server in-process."""
    async with create_connected_server_and_client_session(_local_server) as session:
        yield session


@asynccontextmanager
async def connect_stdio() -> AsyncIterator[ClientSession]:
    """Connect to AURA's own local MCP server as a genuine, separate
    child process. The command is fixed and never derived from any
    caller-supplied value."""
    params = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp.server"])
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            yield session
