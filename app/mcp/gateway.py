"""The ONE controlled entry point for every MCP tool call in AURA.

`app/services/investigation_actions.py` (and nothing else in this
project) calls `MCPGateway.execute(...)`. No other code may call
`app.mcp.client`/`app.mcp.server` directly - this is where every safety
check happens, in this exact order, every time:

    1. MCP enabled check (RULE: MCP is optional)
    2. tool allowlist check (app/mcp/registry.py)
    3. input validation (the tool's own Pydantic input schema)
    4. execution, with a bounded timeout
    5. bounded retry - ONLY for transient execution/timeout failures,
       never for invalid input or a policy violation
    6. output validation (the tool's own Pydantic output schema) -
       MCP output is untrusted external data until this step passes
    7. provenance construction
    8. safe error mapping - an MCP failure is always returned as a
       structured `MCPToolCallResult(status="failed"/"timeout"/...)`,
       never an unmapped exception, so a single failed tool call can
       never crash the investigation (mirrors the exact
       "never-crash-the-loop" contract app/services/investigation_actions.py
       already established for Phase 7's own actions).

This module never decides a verdict, a retry route, an identity match,
or a financial figure - it only executes one approved, schema-validated
tool call and reports what happened.
"""
import asyncio
import concurrent.futures
import json
import time
from datetime import timedelta
from typing import Any, Optional

from mcp.shared.exceptions import McpError
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.errors import (
    MCPExecutionError,
    MCPTimeoutError,
    MCPToolNotAllowedError,
    MCPValidationError,
)
from app.core.logging import get_logger
from app.mcp.client import connect_in_memory
from app.mcp.registry import get_tool_descriptor
from app.mcp.schemas import MCPProvenance, MCPToolCallResult, utc_now_iso
from app.observability import trace_mcp_call

logger = get_logger("mcp.gateway")


def is_mcp_enabled(settings: Optional[Settings] = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.aura_mcp_enabled)


async def _call_tool_once(tool_name: str, arguments: dict, timeout_seconds: float):
    async with connect_in_memory() as session:
        await session.initialize()
        return await session.call_tool(
            tool_name, arguments, read_timeout_seconds=timedelta(seconds=timeout_seconds)
        )


def _run_async(coro: Any) -> Any:
    """Run an async coroutine from sync code, safely regardless of
    whether the calling thread already has a running event loop.

    `app/services/investigation_actions.py` is called both from
    Streamlit (no event loop on that thread) and from a FastAPI `async
    def` route handler that invokes it synchronously inline (there IS a
    running event loop in that case) - a plain `asyncio.run()` would
    raise "cannot be called from a running event loop" in the second
    case, so this detects that and runs the coroutine in a fresh thread
    instead.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


class MCPGateway:
    """Stateless - safe to call from anywhere. All state for one call
    lives entirely within that call's own `execute()` invocation."""

    @staticmethod
    def execute(tool_name: str, raw_input: dict, settings: Optional[Settings] = None) -> MCPToolCallResult:
        settings = settings or get_settings()

        if not is_mcp_enabled(settings):
            return MCPToolCallResult(
                tool_name=tool_name, status="blocked", error="Tool integration is not enabled."
            )

        descriptor = get_tool_descriptor(tool_name)
        if descriptor is None:
            # A programmer error, not a runtime/network failure - raised
            # immediately rather than returned as a soft "failed" result,
            # since no caller in this project should ever construct a
            # request for a tool outside the allowlist.
            raise MCPToolNotAllowedError(log_detail=f"tool not in allowlist or disabled: {tool_name}")

        try:
            validated_input = descriptor.input_schema(**raw_input)
        except ValidationError as exc:
            raise MCPValidationError(log_detail=f"input validation failed: {exc}") from exc

        max_retries = settings.aura_mcp_max_retries
        timeout_seconds = settings.aura_mcp_timeout_seconds
        max_attempts = 1 + max_retries

        with trace_mcp_call(tool_name=tool_name, server_name=descriptor.server_name) as mcp_trace:
            last_error: Optional[Exception] = None
            attempts_made = 0

            for attempt_index in range(max_attempts):
                attempts_made = attempt_index + 1
                start = time.monotonic()
                try:
                    raw_result = _run_async(
                        _call_tool_once(tool_name, validated_input.model_dump(), timeout_seconds)
                    )
                except McpError as exc:
                    duration_ms = int((time.monotonic() - start) * 1000)
                    if "Timed out" in str(exc):
                        last_error = MCPTimeoutError(log_detail=str(exc))
                    else:
                        last_error = MCPExecutionError(log_detail=str(exc))
                    logger.warning(
                        "MCP tool call failed (attempt %d/%d): %s", attempts_made, max_attempts, type(last_error).__name__
                    )
                    continue  # transient - eligible for another attempt
                except Exception as exc:
                    # Anything else from the transport layer is treated
                    # as a non-retryable execution failure - retrying an
                    # unexpected exception type is not known to be safe.
                    duration_ms = int((time.monotonic() - start) * 1000)
                    last_error = MCPExecutionError(log_detail=str(exc))
                    logger.error("MCP tool call raised an unexpected exception: %s", type(exc).__name__)
                    break

                duration_ms = int((time.monotonic() - start) * 1000)

                if raw_result.isError:
                    last_error = MCPExecutionError(log_detail="tool reported an error result")
                    break  # a tool-reported error is not a transient transport failure

                try:
                    raw_text = raw_result.content[0].text if raw_result.content else "{}"
                    output_dict = json.loads(raw_text)
                    validated_output = descriptor.output_schema(**output_dict)
                except (json.JSONDecodeError, ValidationError, IndexError, AttributeError) as exc:
                    # Malformed output is never retried - the tool is
                    # deterministic; a schema mismatch indicates a
                    # version/logic problem retrying will not fix.
                    last_error = MCPValidationError(log_detail=f"tool output failed validation: {exc}")
                    break

                provenance = MCPProvenance(
                    mcp_server=descriptor.server_name,
                    tool_name=tool_name,  # type: ignore[arg-type]
                    retrieved_at=utc_now_iso(),
                    source=validated_output.model_dump().get("url", tool_name),
                )
                output_data = validated_output.model_dump()
                status = "success" if output_data.get("allowed", True) else "no_new_evidence"
                call_result = MCPToolCallResult(
                    tool_name=tool_name,  # type: ignore[arg-type]
                    status=status,
                    output=output_data,
                    provenance=provenance,
                    duration_ms=duration_ms,
                    retry_count=attempts_made - 1,
                )
                mcp_trace.set_outcome(
                    tool_name=tool_name,
                    server_name=descriptor.server_name,
                    call_status=status,
                    duration_ms=duration_ms,
                    retry_count=attempts_made - 1,
                    output_status="valid",
                    evidence_count=1,
                )
                return call_result

            # Every attempt failed - report a safe, structured failure.
            # This is never raised: a failed MCP tool call must never
            # crash the caller's investigation.
            error_type = type(last_error).__name__ if last_error else "MCPExecutionError"
            mcp_trace.set_outcome(
                tool_name=tool_name,
                server_name=descriptor.server_name,
                call_status="timeout" if isinstance(last_error, MCPTimeoutError) else "failed",
                retry_count=attempts_made - 1,
                output_status="invalid" if isinstance(last_error, MCPValidationError) else "none",
                error_type=error_type,
            )
            return MCPToolCallResult(
                tool_name=tool_name,  # type: ignore[arg-type]
                status="timeout" if isinstance(last_error, MCPTimeoutError) else "failed",
                error=last_error.user_message if last_error else "Unknown tool integration failure.",
                retry_count=attempts_made - 1,
            )
