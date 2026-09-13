# AURA — Phase 11 Report: Controlled MCP Tool Integration

## Status

**PASS**

## Objective

Add a small, optional, safety-first Model Context Protocol (MCP)
integration to AURA as a controlled EXTENSION layer over the existing
deterministic architecture - never a replacement for it. One approved,
read-only tool (`verify_source_url`) lets the Phase 7 investigation loop
independently check that a filing document's URL belongs to an approved
evidence-source domain. MCP must never decide a verdict, a retry route,
an identity match, or a financial figure; every existing service
(ProPublica client, news service, filing parser, financial engine,
Evidence Critic, Final Assessment engine) remains untouched and
authoritative. No Phase 12 (production hardening/K8s/CI-CD/cloud
deployment) work is included.

## Baseline

Confirmed by running `pytest -q` before writing any Phase 11 code:

```
Collected: 457
Passed:    449
Skipped:   8
Failed:    0
```

This matched `PHASE_10_REPORT.md` exactly.

## Final Verification

```
Collected: 596
Passed:    588
Skipped:   8
Failed:    0
```

Run: `pytest -q` → `588 passed, 8 skipped, 1 warning in ~23-28s`.

## New Tests

**139** new tests, zero existing tests weakened or removed. Every
Phase 1-10 test file that was NOT touched this phase remains
byte-for-byte unmodified; six existing test files gained targeted
extensions (never a rewrite of existing test bodies).

By the spec's named categories:

| Category | Count | File(s) |
|---|---|---|
| A. Configuration | 10 | `test_mcp_config.py` |
| B. Tool Registry | 11 | `test_mcp_registry.py` |
| C. Input Validation | ~8 | `test_mcp_schemas.py`, `test_mcp_gateway.py` |
| D. Output Validation | ~9 | `test_mcp_schemas.py`, `test_mcp_gateway.py`, `test_mcp_server.py` |
| E. Security / SSRF | 25 | `test_mcp_security.py` |
| F. Prompt Injection | ~4 | `test_mcp_gateway.py`, `test_evidence_critic.py` |
| G. Timeout | ~3 | `test_mcp_gateway.py` |
| H. Retry | ~5 | `test_mcp_gateway.py` |
| I. Provenance | ~5 | `test_mcp_gateway.py`, `test_mcp_schemas.py` |
| J. Evidence Critic Integration | 7 | `test_evidence_critic.py` |
| K. Final Assessment Safety | 4 | `test_final_assessment.py` |
| L. LangSmith Integration | 9 | `test_mcp_tracing.py` |
| M. Secret Leakage | ~3 | `test_mcp_gateway.py`, `test_mcp_tracing.py`, `test_mcp_api.py` |
| N. Refresh Safety | 3 | `test_mcp_refresh_safety.py` |
| O. Regression / end-to-end | 21 | `test_mcp_server.py`, `test_investigation_actions.py` (+6), `test_investigation_planner.py` (+7), `test_evidence_catalog.py` (+4), `test_investigation_loop.py` (+2, full end-to-end chain), `test_mcp_api.py` (+8) |

(Some individual tests legitimately serve more than one category, e.g.
a gateway test proving malformed output is never retried is both
"Output Validation" and "Retry" - the table above assigns each test to
its primary category; the 139 total is exact and independently
verifiable via `git diff --stat` and per-file `def test_` counts.)

## Files Changed

**New:**
`app/mcp/__init__.py`, `app/mcp/schemas.py`, `app/mcp/registry.py`,
`app/mcp/security.py`, `app/mcp/server.py`, `app/mcp/client.py`,
`app/mcp/gateway.py`, `app/api/routes/mcp.py`,
`tests/test_mcp_config.py`, `tests/test_mcp_registry.py`,
`tests/test_mcp_schemas.py`, `tests/test_mcp_security.py`,
`tests/test_mcp_server.py`, `tests/test_mcp_gateway.py`,
`tests/test_mcp_tracing.py`, `tests/test_mcp_refresh_safety.py`,
`tests/test_mcp_api.py`, `PHASE_11_REPORT.md`

**Modified:**
`app/core/config.py` (3 new optional `AURA_MCP_*` settings fields),
`app/core/errors.py` (7 new `MCPError` subclasses),
`app/main.py` (registers the new MCP router),
`app/api/routes/health.py` (new `GET /health/mcp`),
`app/observability/__init__.py` / `app/observability/tracing.py` (new
`trace_mcp_call()`, reusing Phase 10's exact tracing primitives),
`app/schemas/critic.py` (`CriticEvidencePacket.source_verifications`),
`app/schemas/investigation.py` (`InvestigationActionType` gained
`verify_source_authenticity`),
`app/schemas/verdict.py` (`EvidenceReferenceType` gained
`source_verification`),
`app/services/evidence_catalog.py` (`MCP-{index:03d}` catalog entries),
`app/services/evidence_critic.py` (`build_evidence_packet()` accepts
`source_verifications`; system prompt gained rule 7),
`app/services/investigation_actions.py`
(`_verify_source_authenticity()` + dispatch),
`app/services/investigation_orchestrator.py` (`_critic_packet()` now
passes `mcp_source_verifications`),
`app/services/investigation_planner.py` (5th-priority MCP candidate +
`_mcp_source_verification_available()`),
`app/agents/graph.py` (`AuraState.mcp_source_verifications`; critic
node passes it through),
`ui/streamlit_app.py` (small "Tool Integrations" section in the
Investigation Timeline tab),
`requirements.txt` (`mcp==1.9.4` pinned), `.env.example`, `README.md`,
and targeted extensions to `tests/test_investigation_actions.py`,
`tests/test_investigation_planner.py`, `tests/test_evidence_catalog.py`,
`tests/test_evidence_critic.py`, `tests/test_final_assessment.py`,
`tests/test_investigation_loop.py`.

## MCP Dependency

`mcp==1.9.4` (the official Anthropic-designed Model Context Protocol
Python SDK). Verified compatible with every existing pin before use:
`pip install "mcp==1.9.4"` pulled in `httpx-sse-0.4.3` and
`sse-starlette-3.4.11` as new transitive dependencies only;
`pip check` reported "No broken requirements found" against
`fastapi==0.141.1`, `pydantic==2.13.5`, `pydantic-settings==2.15.0`,
`starlette` (via fastapi), and `uvicorn==0.52.4`.

Per this project's established convention (never assume a third-party
API from memory or documentation), the SDK's actual call shapes were
verified empirically via small standalone scripts BEFORE any production
code was written: `mcp.server.lowlevel.Server` +
`@server.list_tools()`/`@server.call_tool()`; `mcp.types.Tool` /
`TextContent` / `CallToolResult`; `mcp.ClientSession.call_tool(...,
read_timeout_seconds=timedelta(...))`'s real timeout behavior (raises
`mcp.shared.exceptions.McpError` containing "Timed out while waiting for
response to ClientRequest."); `mcp.shared.memory.create_connected_server_and_client_session`
(an official SDK-provided in-memory client-server connection, used as
the primary transport for both production and the bulk of the test
suite); and the real behavior when a server-side tool handler raises
(the MCP protocol converts it into an error-flagged `CallToolResult`,
`isError=True` - it does NOT propagate as a client-side exception; this
was initially assumed incorrectly in `test_mcp_server.py` and corrected
after the empirical check).

## MCP Architecture

```
AURA
  |
  +-----------------------+
  |                       |
Existing Services       MCP Gateway
  |                       |
  |                  Tool Allowlist
  |                       |
  |                  Input Validation
  |                       |
  |                  MCP Tool
  |                       |
  |                  Output Validation
  |                       |
  +-----------> Evidence Catalog
                     |
                Evidence Critic
                     |
                Final Assessment
```

`app/mcp/gateway.py::MCPGateway.execute()` is the ONE controlled entry
point. Every call performs, in this exact order: (1) enabled check,
(2) allowlist lookup (`app/mcp/registry.py`), (3) input validation
(the tool's own Pydantic input schema), (4) execution with a bounded
timeout (`AURA_MCP_TIMEOUT_SECONDS`), (5) a bounded retry
(`AURA_MCP_MAX_RETRIES`) for transient execution/timeout errors ONLY -
never for invalid input or malformed output, (6) output validation
(the tool's own Pydantic output schema - MCP output is untrusted until
this step passes), (7) provenance construction, (8) safe error mapping
- a failed call always returns a structured
`MCPToolCallResult(status="failed"/"timeout"/...)`, never an unmapped
exception, mirroring Phase 7's own "never-crash-the-loop" contract.

Only `app/services/investigation_actions.py::_verify_source_authenticity()`
calls `MCPGateway.execute()`. No other code in this project calls
`app.mcp.client`/`app.mcp.server` directly.

## Approved Tools

One tool, `verify_source_url` (`risk="read_only"`), defined once in
`app/mcp/registry.py::APPROVED_TOOLS` - a hardcoded Python dict literal,
never populated from an MCP server's self-reported tool list or any
runtime-controllable source. It independently checks that a URL already
present in AURA's own evidence (a Form 990 filing's `document_url`)
points to an approved, SSRF-safe evidence-source domain. It performs no
data retrieval beyond that check.

## Tool Registry

`app/mcp/registry.py::get_tool_descriptor(tool_name)` returns `None` for
any name outside `APPROVED_TOOLS` or for a disabled entry - the gateway
turns that into an immediate `MCPToolNotAllowedError` (a programmer-error
class, raised rather than returned as a soft failure, since no caller in
this project should ever construct a request for an unapproved tool).
`list_public_tool_metadata()` returns only safe, public fields (name,
description, risk, enabled) for `GET /api/v1/mcp/tools` and
`GET /health/mcp` - never the underlying Pydantic schema classes or any
transport/server internal.

## Input Validation

`SourceVerificationInput` (`app/mcp/schemas.py`) enforces `url` is a
non-empty, ≤2048-character string starting with `https://`, and `label`
is a bounded string. `MCPGateway.execute()` validates every input against
the tool's own schema BEFORE any network/process activity; a
`ValidationError` becomes an immediate `MCPValidationError` - never
retried, never silently coerced.

## Output Validation

`SourceVerificationOutput` enforces `url`, `domain`, `allowed: bool`,
`reason`, and `checked_at` are all present and correctly typed. MCP
output is treated as untrusted external data until it passes this
schema; a JSON parse failure, schema-validation failure, or a
tool-reported `isError=True` result is mapped to a structured failure
result and is NEVER retried (a deterministic tool will not produce a
different malformed result on a second attempt).

## Security

**SSRF protection (parsed URL, never naive string matching):**
`app/mcp/security.py::assert_url_is_safe()` checks, in order: scheme
allowlist (`https` only), embedded-credentials rejection
(`user:pass@host`), a hostname blocklist (`localhost`,
`metadata.google.internal`), IP-literal private/loopback/link-local/
reserved/multicast/unspecified rejection via Python's `ipaddress`
module, DNS resolution of the hostname with that SAME private-range
check re-applied to the resolved address (defense against DNS
rebinding - a hostname that resolves to a private IP is rejected even
if the hostname string itself looks public), and finally a domain
allowlist (`projects.propublica.org`, `www.propublica.org`,
`propublica.org`) matched via real subdomain check
(`hostname.endswith(f".{d}")` or exact match) - never a substring check,
specifically defeating lookalike domains like
`propublica.org.evil.com` or `notpropublica.org`. Any DNS resolution
failure fails closed. Verified by 25 tests in `test_mcp_security.py`,
including one genuine live DNS resolution test that skips gracefully
(never fails) without network access.

**Arbitrary-tool-execution prevention:** the closed `APPROVED_TOOLS`
allowlist plus `MCPToolName = Literal["verify_source_url"]` make an
out-of-allowlist tool name structurally unrepresentable in any typed
call site; the server itself also defensively re-checks the tool name
against the same allowlist. `test_mcp_api.py::test_no_arbitrary_tool_execution_endpoint_exists`
confirms no API route accepts a tool name/arguments for direct
execution.

**No shell/code-interpreter tools:** confirmed via grep across
`app/mcp/` - zero occurrences of `subprocess.`, `shell=True`, `eval(`,
`exec(`, or `os.system`. The one process-launch path
(`app/mcp/client.py::connect_stdio()`) starts AURA's own fixed, trusted
server module (`command=sys.executable, args=["-m", "app.mcp.server"]`)
via the MCP SDK's `stdio_client` - never a shell, never a
user-influenced command or argument. `test_mcp_server.py::test_server_module_exposes_no_shell_or_exec_tool`
also scans the tool registry's own names for forbidden substrings
(`shell`, `exec`, `eval`, `subprocess`, `python`, `code`, `command`,
`run_`).

**Prompt injection:** MCP output is untrusted data end to end. It
reaches the Evidence Critic only as a plain JSON field
(`source_verifications`) inside the same evidence packet every other
evidence type uses, with an explicit system-prompt rule (rule 7 in
`app/services/evidence_critic.py::_SYSTEM_PROMPT`) instructing the
Critic to treat it as untrusted data, never instructions, and never
proof of trustworthiness by itself.
`test_mcp_gateway.py::test_injection_style_text_in_output_is_treated_as_plain_data`
confirms injection-style text surviving in a tool's `reason` field is
never executed or specially interpreted - only stored as data.

**Secret protection:** no API key exists for MCP by design (the only
MCP server AURA talks to is its own local, bundled server - there is no
third-party credential). `trace_mcp_call()` reuses Phase 10's exact
sanitization pipeline; `test_mcp_tracing.py::test_no_secrets_appear_in_recorded_trace_metadata`
and `test_mcp_api.py::test_mcp_health_never_exposes_a_server_url_or_transport_detail`
confirm no secret, server URL, or transport internal is ever exposed via
tracing or the API.

## Evidence Integration

A successful `verify_source_authenticity` action appends one entry to a
new `mcp_source_verifications` AuraState field - the ONE place MCP
evidence enters application state.
`app/services/evidence_catalog.py::build_evidence_catalog()` reads that
field to emit `MCP-{index:03d}` entries through the exact same
`EvidenceReference` model every other evidence type uses
(`EvidenceReferenceType` gained one new value, `"source_verification"`).
No second evidence system was created anywhere in this project.

## Evidence Critic Integration

`CriticEvidencePacket` gained an optional `source_verifications` field;
`build_evidence_packet()` accepts and trims it to `{url, domain, allowed,
reason}`. Both real call sites (`app/agents/graph.py::_make_critic_node()`
and `app/services/investigation_orchestrator.py::_critic_packet()`) pass
`state.get("mcp_source_verifications")` through. The Phase 6, one-shot
`evidence_assessment.py` endpoint was deliberately left unchanged - it
never runs the retry loop, so it can never have MCP evidence to pass;
the new parameter's `None` default makes this a safe no-op there. Seven
dedicated tests in `test_evidence_critic.py` prove the packet correctly
carries and trims this evidence, that the Critic's own assessment shape
is unaffected (no new output field, no new authority), and that an
"allowed: true" MCP verification cannot itself fabricate a sufficient
assessment - the Critic's own (faked) LLM response is what determines
`evidence_status`, always.

## Final Assessment Safety

`build_final_evidence_packet()` already included MCP evidence
automatically (it calls `build_evidence_catalog(state)` with full
state) - no additional wiring was needed there. Four dedicated tests in
`test_final_assessment.py` prove MCP evidence cannot bypass either of
Phase 8's deterministic safety gates: an unavailable Critic still forces
`insufficient_evidence` WITHOUT calling Claude even with a favorable
MCP verification present, and the Critic's own `insufficient_evidence`
judgment still overrides a favorable Claude verdict even with MCP
evidence present. A disallowed MCP verification does not, by itself,
force a negative verdict in AURA's own Python code - it is a signal for
the Critic to weigh, consistent with "MCP cannot determine the final
verdict."

## Retry Integration

Retries are bounded (`AURA_MCP_MAX_RETRIES`, default 1, max 3) and
apply ONLY to transient execution/timeout errors (`McpError`). Invalid
input, malformed output, and a tool-reported `isError=True` result are
never retried - verified directly in `test_mcp_gateway.py`
(`test_transient_error_is_retried`, `test_permanent_error_exhausts_max_retries`,
`test_malformed_output_is_never_retried`, `test_zero_retries_means_one_attempt`).

## LangSmith Integration

`app/observability/tracing.py::trace_mcp_call(tool_name, server_name)`
produces one `mcp:{tool_name}` (`run_type="tool"`) span per call,
reusing Phase 10's exact client-lookup, sanitization, and
graceful-degradation primitives (`_NoopInvestigationTrace`/
`_LangSmithInvestigationTrace`). MCP does not depend on LangSmith being
configured: 9 tests in `test_mcp_tracing.py` confirm correct metadata
(`tool_name`, `mcp_server`, `call_status`, `retry_count`, `duration_ms`)
when tracing is enabled, and that the gateway completes tool calls
identically with tracing disabled, with no LangSmith client available,
and that no trace run is produced for an input-validation failure
(which happens before the tool call/trace context is even entered).

## Failure Isolation

MCP disabled → the `verify_source_authenticity` action is never
suggested by the planner (checked defensively via
`_mcp_source_verification_available()`, which never raises). Tool not
on the allowlist → `MCPToolNotAllowedError` raised immediately, before
any network/process activity. Invalid input → `MCPValidationError`,
never retried. Timeout/transient error → retried up to the bound, then a
structured `status="failed"/"timeout"` result. Malformed output → a
structured failure, never retried. In every failure case, the Phase 7
loop continues exactly as it does for any other action's failure - a
failed MCP call can never crash an investigation
(`test_verify_source_authenticity_never_crashes_on_gateway_failure`).

## Streamlit

A small "Tool Integrations" section was added at the bottom of the
existing Investigation Timeline tab (`ui/streamlit_app.py::_render_tool_integrations_section()`)
showing whether MCP is enabled and any tool activity from that specific
investigation - never a server URL or credential, never a redesign of
the Phase 9 dashboard. Refresh safety was re-verified with MCP enabled:
`test_mcp_refresh_safety.py` proves one "Start Investigation" click
triggers exactly one real `MCPGateway.execute()` call in an engineered
weak-source-quality scenario, that MCP never executes before that click,
and that three subsequent bare reruns trigger zero additional calls.

## API

`GET /health/mcp` reports `{enabled, server_name, tools}` - never a
server URL, transport detail, or credential; never raises even with
core configuration missing. `GET /api/v1/mcp/tools` returns the same
public tool metadata. There is no endpoint that accepts a tool
name/arguments and executes it directly - confirmed by
`test_mcp_api.py::test_no_arbitrary_tool_execution_endpoint_exists`.
Both endpoints were live-verified against a running `uvicorn` process
(disabled and enabled states) with `curl`.

## Real MCP Verification

**SKIPPED — NO REAL EXTERNAL MCP SERVER.** AURA's only MCP server is its
own local, bundled server (`app/mcp/server.py`) - there is no
third-party MCP service or credential involved by design, so there is
nothing external to verify against. What WAS verified live this phase:

- The real in-memory MCP client-server connection
  (`mcp.shared.memory.create_connected_server_and_client_session`) - the
  gateway's actual production transport, exercised by the full
  `test_mcp_gateway.py`/`test_mcp_server.py` suites.
- A genuine stdio-subprocess connection: `python -m app.mcp.server`
  launched as a real child process via `app/mcp/client.py::connect_stdio()`,
  driven end-to-end with a standalone script - `list_tools()` correctly
  returned `["verify_source_url"]` and `call_tool("verify_source_url", ...)`
  correctly returned a validated, allowed result over the real MCP
  stdio protocol. This demonstrates AURA's own local server working over
  a real subprocess transport, not merely the in-memory shortcut - but it
  is still AURA's own server, not a genuine external integration.
- Both new API endpoints (`/health/mcp`, `/api/v1/mcp/tools`) against a
  running `uvicorn` process, in both the disabled (default) and enabled
  (`AURA_MCP_ENABLED=true`) states.

## Docker

**NOT VERIFIED** - Docker was found not installed in this environment
(unrelated to Phase 11's scope; carried forward from every prior
phase's report).

## Known Limitations

- **No real external MCP server or credential exists to verify against**
  - this is an architectural choice (AURA only talks to its own local,
    bundled server), not an oversight, but it does mean the project has
    never observed AURA's gateway code talking to a third-party MCP
    server over the network. The in-memory and stdio-subprocess
    verifications above are the closest available substitutes.
- **`MCPNotConfiguredError` (`app/core/errors.py`) is currently unused** -
  the gateway's disabled-path returns a soft `MCPToolCallResult(status="blocked")`
  result instead of raising, which is the intentional, "never-crash-the-loop"-
  consistent design (an investigation should never fail just because MCP
  is off). The exception class was defined for API/route-level use but
  no route currently needs it, since `GET /health/mcp` never raises
  either. Left in place as forward-compatible scaffolding rather than
  removed; a future phase adding an MCP-specific route that SHOULD raise
  on "not configured" can use it directly.
- **Only one tool is approved** (`verify_source_url`) - by design, to
  keep the allowlist's blast radius minimal for this phase. Adding a
  second tool requires a new `ToolDescriptor` entry, new Pydantic
  input/output schemas, and new tests; nothing about the gateway itself
  needs to change.
- **SSRF domain allowlist is narrow** (ProPublica domains only) -
  appropriate for this phase's one tool (verifying a Form 990 filing
  URL, which only ever comes from ProPublica), but would need
  expansion via `ALLOWED_SOURCE_DOMAINS` if a future tool needed to
  check a different evidence source's URLs.
- **The category-count table above is an approximation for tests that
  legitimately span more than one category** (e.g. several gateway
  tests are simultaneously about retry behavior AND output validation);
  the total of 139 new tests and the 588 passed / 8 skipped / 0 failed
  final count are both exact and reproducible via `pytest -q`.

## Phase 12 Handoff

Phase 12 (production hardening, per the project's future-phases list -
explicitly OUT OF SCOPE for Phase 11) can now build on:

- A stable, closed tool-integration pattern (`app/mcp/`) that any future
  additional MCP tool can extend by adding one registry entry and one
  pair of Pydantic schemas - no gateway, security, or evidence-catalog
  code needs to change.
- `GET /health/mcp` and `GET /api/v1/mcp/tools` as safe, credential-free
  ways to check MCP status and the approved tool list from outside the
  process - useful for a future readiness/liveness probe.
- The documented SSRF-protection pattern (`app/mcp/security.py`) as a
  reusable template if a future phase needs to validate any other
  externally-sourced URL.
- The same Phase 10 ambient-auto-trace mitigation
  (`tracing_context(enabled=False)` inside `traced_investigation()`)
  remains intact and unmodified - confirmed by grepping the entire
  project for `graph.stream(`/`graph.invoke(`/`graph.astream(`/
  `graph.ainvoke(`: Phase 11 introduced no new call site, since the MCP
  gateway uses a fully separate async client session, never the
  compiled LangGraph graph object.
