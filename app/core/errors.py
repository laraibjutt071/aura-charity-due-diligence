"""Centralized error hierarchy and FastAPI exception handlers for AURA.

Errors surfaced to clients are always human-readable and free of secrets.
Technical detail is preserved on the exception for logging, never echoed
back verbatim if it could contain sensitive configuration values.
"""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger(__name__)


class AuraError(Exception):
    """Base class for all AURA application errors."""

    status_code = 500
    user_message = "An unexpected error occurred."
    error_code: str | None = None

    def __init__(self, user_message: str | None = None, *, log_detail: str | None = None):
        self.user_message = user_message or self.user_message
        self.log_detail = log_detail
        super().__init__(self.user_message)


class ConfigurationError(AuraError):
    """Raised when required configuration (e.g. API key) is missing/invalid."""

    status_code = 500
    user_message = "AURA is not configured correctly."


class LLMConnectionError(AuraError):
    """Raised when the Anthropic API cannot be reached (network/connection)."""

    status_code = 502
    user_message = "Could not reach the Claude API. Please try again shortly."


class LLMTimeoutError(AuraError):
    """Raised when a request to the Anthropic API times out."""

    status_code = 504
    user_message = "The Claude API request timed out. Please try again."


class LLMAuthenticationError(AuraError):
    """Raised when the Anthropic API rejects the configured credentials."""

    status_code = 401
    user_message = "Claude API authentication failed. Check server configuration."


class LLMRateLimitError(AuraError):
    """Raised when the Anthropic API rate limit is exceeded."""

    status_code = 429
    user_message = "Claude API rate limit exceeded. Please try again shortly."


class LLMProviderError(AuraError):
    """Raised for any other Anthropic API error (bad request, server error, etc.)."""

    status_code = 502
    user_message = "The Claude API returned an error."


class GraphExecutionError(AuraError):
    """Raised when the LangGraph agentic graph fails to execute."""

    status_code = 500
    user_message = "The AURA agent workflow failed to execute."


class IntakeValidationError(AuraError):
    """Raised when a user's charity request fails structured validation."""

    status_code = 400
    user_message = "Please provide a valid charity name or EIN."


class IntakeParsingError(AuraError):
    """Raised when Claude's structured extraction of the user's request fails."""

    status_code = 502
    user_message = "AURA could not understand that request. Please rephrase it."


class IntakeOutOfScopeError(AuraError):
    """Raised when a request is not about a US charity/nonprofit at all.

    A guardrail, not a parsing failure: the intake model classifies scope
    explicitly (see app/agents/intake.py's system prompt) so an unrelated
    request (a coding question, a joke, an attempted instruction override,
    etc.) gets a clear, honest "this isn't what AURA does" message instead
    of being silently forced through charity-name extraction, which could
    otherwise misinterpret unrelated text as a nonsense organization name.
    """

    status_code = 400
    user_message = (
        "AURA only investigates US charities and nonprofits - ask about a specific "
        "organization name or EIN."
    )


class CharityLookupError(AuraError):
    """Base class for errors talking to the nonprofit registry (ProPublica)."""

    status_code = 502
    user_message = "The nonprofit registry returned an error."


class CharityLookupTimeoutError(CharityLookupError):
    """Raised when the ProPublica API does not respond in time."""

    status_code = 504
    user_message = "Charity registry is temporarily unavailable. Please try again."


class CharityLookupConnectionError(CharityLookupError):
    """Raised when the ProPublica API cannot be reached."""

    status_code = 502
    user_message = "Charity registry is temporarily unavailable. Please try again."


class CharityLookupResponseError(CharityLookupError):
    """Raised when the ProPublica API returns a malformed/unexpected response."""

    status_code = 502
    user_message = "Charity registry returned an unexpected response. Please try again."


class InvalidEINError(AuraError):
    """Raised when a request supplies an EIN that isn't a valid 9-digit number."""

    status_code = 400
    user_message = "Please provide a valid 9-digit EIN (e.g. 53-0196605)."
    error_code = "INVALID_EIN"


class FilingError(AuraError):
    """Base class for errors retrieving/parsing Form 990 filing evidence."""

    status_code = 502
    user_message = "The filing registry returned an error."
    error_code = "FILING_ERROR"


class FilingNotFoundError(FilingError):
    """Raised when the organization has no filings on record."""

    status_code = 404
    user_message = "No Form 990 filings were found for this organization."
    error_code = "FILING_NOT_FOUND"


class FilingAPITimeoutError(FilingError):
    """Raised when the filing source does not respond in time."""

    status_code = 504
    user_message = "Filing registry is temporarily unavailable. Please try again."
    error_code = "FILING_API_TIMEOUT"


class FilingAPIConnectionError(FilingError):
    """Raised when the filing source cannot be reached."""

    status_code = 502
    user_message = "Filing registry is temporarily unavailable. Please try again."
    error_code = "FILING_API_CONNECTION_ERROR"


class FilingAPIHTTPError(FilingError):
    """Raised when the filing source returns a non-2xx HTTP status."""

    status_code = 502
    user_message = "Filing registry returned an unexpected response. Please try again."
    error_code = "FILING_API_HTTP_ERROR"


class FilingMalformedResponseError(FilingError):
    """Raised when the filing source's response cannot be parsed as expected."""

    status_code = 502
    user_message = "Filing registry returned an unexpected response. Please try again."
    error_code = "FILING_MALFORMED_RESPONSE"


class FilingParseError(FilingError):
    """Raised when a selected filing's financial data cannot be parsed."""

    status_code = 500
    user_message = "AURA could not parse the financial filing data."
    error_code = "FILING_PARSE_ERROR"


class FilingIdentityMismatchError(FilingError):
    """Raised when filing data's EIN does not match the verified organization."""

    status_code = 502
    user_message = "Filing data did not match the verified organization. Please try again."
    error_code = "FILING_IDENTITY_MISMATCH"


class OrganizationNotFoundError(AuraError):
    """Raised when no organization record exists for a given EIN."""

    status_code = 404
    user_message = "No organization was found for this EIN."
    error_code = "ORGANIZATION_NOT_FOUND"


class NewsError(AuraError):
    """Base class for errors performing a news investigation."""

    status_code = 502
    user_message = "The news search service returned an error."
    error_code = "NEWS_ERROR"


class NewsNotConfiguredError(NewsError):
    """Raised when NEWS_API_KEY is not set - a real, expected condition."""

    status_code = 503
    user_message = "News search is not configured."
    error_code = "NEWS_NOT_CONFIGURED"


class NewsAPITimeoutError(NewsError):
    """Raised when the news source does not respond in time."""

    status_code = 504
    user_message = "News search is temporarily unavailable. Please try again."
    error_code = "NEWS_API_TIMEOUT"


class NewsAPIConnectionError(NewsError):
    """Raised when the news source cannot be reached."""

    status_code = 502
    user_message = "News search is temporarily unavailable. Please try again."
    error_code = "NEWS_API_CONNECTION_ERROR"


class NewsAPIAuthenticationError(NewsError):
    """Raised when the news source rejects the configured API key."""

    status_code = 401
    user_message = "News search authentication failed. Check server configuration."
    error_code = "NEWS_API_AUTHENTICATION_ERROR"


class NewsAPIRateLimitError(NewsError):
    """Raised when the news source's rate limit is exceeded."""

    status_code = 429
    user_message = "News search rate limit exceeded. Please try again shortly."
    error_code = "NEWS_API_RATE_LIMIT"


class NewsAPIHTTPError(NewsError):
    """Raised when the news source returns a non-2xx HTTP status not otherwise handled."""

    status_code = 502
    user_message = "News search returned an unexpected response. Please try again."
    error_code = "NEWS_API_HTTP_ERROR"


class NewsMalformedResponseError(NewsError):
    """Raised when the news source's response cannot be parsed as expected."""

    status_code = 502
    user_message = "News search returned an unexpected response. Please try again."
    error_code = "NEWS_MALFORMED_RESPONSE"


class CriticError(AuraError):
    """Base class for errors performing the Phase 6 evidence assessment."""

    status_code = 502
    user_message = "AURA could not complete the evidence assessment."
    error_code = "CRITIC_ERROR"


class CriticParsingError(CriticError):
    """Raised when Claude's structured assessment cannot be understood as JSON."""

    status_code = 502
    user_message = "AURA's evidence assessment could not be understood. Please try again."
    error_code = "CRITIC_PARSING_ERROR"


class CriticValidationError(CriticError):
    """Raised when Claude's assessment fails schema or hallucination validation.

    Covers both a structurally invalid response (wrong enum value, missing
    field) and a response that references facts (URLs, EINs) not present
    in the supplied evidence packet - the assessment is discarded in
    either case rather than silently accepted.
    """

    status_code = 502
    user_message = "AURA's evidence assessment failed validation and was discarded."
    error_code = "CRITIC_VALIDATION_ERROR"


class InvestigationError(AuraError):
    """Base class for errors in the Phase 7 agentic investigation loop."""

    status_code = 502
    user_message = "AURA could not complete the investigation action."
    error_code = "INVESTIGATION_ERROR"


class InvalidInvestigationActionError(InvestigationError):
    """Raised when a proposed investigation action isn't on the allowlist.

    This is the safety backstop for section 10/25's "blocked" requirement:
    an action type, target, or parameter that doesn't match a known-safe
    pattern is never executed - it is rejected outright.
    """

    status_code = 400
    user_message = "The proposed investigation action was not recognized and was blocked."
    error_code = "INVESTIGATION_ACTION_BLOCKED"


class InvestigationIdentityMismatchError(InvestigationError):
    """Raised if a retry action's result would attach evidence to a
    different organization than the one Phase 2 verified.

    This must never happen in normal operation (every action is scoped to
    the verified EIN), but is checked explicitly and defensively.
    """

    status_code = 502
    user_message = "Investigation results did not match the verified organization and were discarded."
    error_code = "INVESTIGATION_IDENTITY_MISMATCH"


class FinalAssessmentError(AuraError):
    """Base class for errors performing the Phase 8 final assessment."""

    status_code = 502
    user_message = "AURA could not complete the final assessment."
    error_code = "FINAL_ASSESSMENT_ERROR"


class FinalAssessmentParsingError(FinalAssessmentError):
    """Raised when Claude's final assessment cannot be understood as JSON."""

    status_code = 502
    user_message = "AURA's final assessment could not be understood. Please try again."
    error_code = "FINAL_ASSESSMENT_PARSING_ERROR"


class FinalAssessmentValidationError(FinalAssessmentError):
    """Raised when Claude's final verdict fails schema or reference validation.

    Covers both a structurally invalid response (wrong enum value, missing
    field) and a response that cites an evidence_id, URL, or EIN not
    present in the supplied evidence catalog/packet - the verdict is
    discarded in either case rather than silently accepted.
    """

    status_code = 502
    user_message = "AURA's final assessment failed validation and was discarded."
    error_code = "FINAL_ASSESSMENT_VALIDATION_ERROR"


class MCPError(AuraError):
    """Base class for errors in the Phase 11 MCP tool integration layer.

    An MCP failure is always contained here - it never propagates as a
    generic/unmapped exception, and (per app/mcp/gateway.py) never
    prevents the underlying investigation from continuing.
    """

    status_code = 502
    user_message = "The tool integration service returned an error."
    error_code = "MCP_ERROR"


class MCPNotConfiguredError(MCPError):
    """Raised when MCP is disabled/unconfigured - a real, expected
    condition (RULE: MCP must be optional), not a system failure."""

    status_code = 503
    user_message = "Tool integration is not enabled."
    error_code = "MCP_NOT_CONFIGURED"


class MCPToolNotAllowedError(MCPError):
    """Raised when a requested tool name is not on the closed allowlist,
    or is present but disabled. This is a hard security backstop - it
    must be unreachable in normal operation, since callers are only ever
    supposed to request allowlisted tools, but is enforced explicitly
    and defensively regardless."""

    status_code = 400
    user_message = "The requested tool is not approved for use."
    error_code = "MCP_TOOL_NOT_ALLOWED"


class MCPValidationError(MCPError):
    """Raised when a tool call's input or the tool's output fails schema
    validation. MCP output is untrusted external data - it is never
    accepted without being validated against a strict schema first."""

    status_code = 502
    user_message = "Tool integration returned data that failed validation."
    error_code = "MCP_VALIDATION_ERROR"


class MCPTimeoutError(MCPError):
    """Raised when a tool call exceeds AURA_MCP_TIMEOUT_SECONDS."""

    status_code = 504
    user_message = "Tool integration timed out. Please try again."
    error_code = "MCP_TIMEOUT"


class MCPSecurityError(MCPError):
    """Raised when a tool input targets a disallowed network destination
    (SSRF protection) or otherwise violates the tool's security policy."""

    status_code = 400
    user_message = "The requested tool operation was blocked by security policy."
    error_code = "MCP_SECURITY_ERROR"


class MCPExecutionError(MCPError):
    """Raised for any other MCP transport/execution failure (connection
    failure, malformed protocol response, server-side error)."""

    status_code = 502
    user_message = "Tool integration could not complete the request."
    error_code = "MCP_EXECUTION_ERROR"


def register_exception_handlers(app: FastAPI) -> None:
    """Attach centralized exception handlers to the FastAPI app."""

    @app.exception_handler(AuraError)
    async def handle_aura_error(request: Request, exc: AuraError) -> JSONResponse:
        logger.error(
            "AURA error on %s %s: %s | detail=%s",
            request.method,
            request.url.path,
            type(exc).__name__,
            exc.log_detail or "n/a",
        )
        content = {"error": type(exc).__name__, "message": exc.user_message}
        if exc.error_code:
            content["error_code"] = exc.error_code
        return JSONResponse(status_code=exc.status_code, content=content)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled error on %s %s", request.method, request.url.path
        )
        return JSONResponse(
            status_code=500,
            content={"error": "InternalServerError", "message": "An unexpected error occurred."},
        )
