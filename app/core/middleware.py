"""Phase 12 production-hardening ASGI middleware.

Three independent, deliberately simple protections - none of them change
any application behavior for a legitimate, well-formed request:

1. `RequestSizeLimitMiddleware` - rejects an oversized request body
   BEFORE it is read into memory or handed to Pydantic. Without this, an
   attacker can send an arbitrarily large body to `/api/v1/charities/identify`
   and force AURA to buffer the whole thing before `IdentifyRequest.query`'s
   `max_length=500` ever gets a chance to reject it.

2. `RateLimitMiddleware` - a small, in-memory, fixed-window limiter scoped
   to the expensive POST endpoints (the ones that call Claude and/or a
   real external API). This is intentionally NOT a distributed rate
   limiter - it protects a single AURA process from one client
   accidentally (or deliberately) triggering unbounded Claude/ProPublica/
   NewsAPI.org calls in a short window. A multi-process/multi-instance
   production deployment would need a shared store (Redis, etc.) - see
   PHASE_12_REPORT.md "Known Limitations" for why that was not added here
   (no such infrastructure exists elsewhere in this project, and adding
   one merely to rate-limit would violate this phase's "no unnecessary
   infrastructure" instruction).

3. `RequestLoggingMiddleware` - attaches a short request-correlation ID to
   every request/response and logs method, path, status, and duration
   (never headers, body, or query parameters, which could contain a
   charity name or other request content) - the audit-trail requirement
   from PHASE_12_REPORT.md "Logging & Audit Trail".

All three degrade safely: a middleware bug must never crash a request it
doesn't need to touch (see the defensive `except Exception` in
`RateLimitMiddleware`).
"""
import time
import uuid
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from app.core.logging import get_logger

logger = get_logger("api.middleware")

# 256 KB is generously larger than any legitimate AURA request body (the
# largest today is IdentifyRequest.query, capped at 500 characters) while
# still bounding worst-case memory use per request.
DEFAULT_MAX_BODY_BYTES = 256 * 1024

# Expensive endpoints only - health checks and the read-only MCP tool
# listing are cheap, local, and never call an external service.
_RATE_LIMITED_PREFIX = "/api/v1/"
DEFAULT_RATE_LIMIT_REQUESTS = 20
DEFAULT_RATE_LIMIT_WINDOW_SECONDS = 60.0


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject a request whose declared Content-Length exceeds the limit
    with 413, before Starlette/FastAPI reads the body into memory.

    A missing/invalid Content-Length header is not itself rejected here
    (chunked transfer encoding has none) - uvicorn's own server-level
    limits still bound an unbounded chunked body; this middleware's job
    is specifically the common, cheap-to-check case of a client that
    declares an oversized body upfront.
    """

    def __init__(self, app: ASGIApp, max_body_bytes: int = DEFAULT_MAX_BODY_BYTES):
        super().__init__(app)
        self._max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                declared_size = int(content_length)
            except ValueError:
                declared_size = None
            if declared_size is not None and declared_size > self._max_body_bytes:
                logger.warning(
                    "Rejected oversized request body: path=%s declared_size=%d limit=%d",
                    request.url.path, declared_size, self._max_body_bytes,
                )
                return JSONResponse(
                    status_code=413,
                    content={
                        "error": "RequestTooLarge",
                        "message": f"Request body exceeds the maximum allowed size of {self._max_body_bytes} bytes.",
                    },
                )
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window, in-memory request limiter for expensive `/api/v1/*`
    calls, keyed by client IP.

    Deliberately simple (a per-key deque of recent request timestamps,
    pruned on each check) - correct for a single-process deployment,
    which is this project's actual deployment shape (see Dockerfile /
    docker-compose.yml). Never raises: a bug in the limiter's own
    bookkeeping must never block a legitimate request.
    """

    def __init__(
        self,
        app: ASGIApp,
        max_requests: int = DEFAULT_RATE_LIMIT_REQUESTS,
        window_seconds: float = DEFAULT_RATE_LIMIT_WINDOW_SECONDS,
        path_prefix: str = _RATE_LIMITED_PREFIX,
    ):
        super().__init__(app)
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._path_prefix = path_prefix

    def _hits_store(self, request: Request) -> dict[str, deque]:
        # Stored on the top-level FastAPI app's `.state` (via
        # `request.app`, not the constructor's `app` argument - which for
        # a non-outermost middleware is only the NEXT ASGI callable in the
        # stack, not necessarily the application itself) so tests can
        # deterministically reset it between cases via
        # `reset_rate_limit_state(app)` - the same singleton FastAPI `app`
        # object is reused across this project's entire test session.
        state = request.app.state
        if not hasattr(state, "rate_limit_hits"):
            state.rate_limit_hits = defaultdict(deque)
        return state.rate_limit_hits

    def _client_key(self, request: Request) -> str:
        client = request.client
        return client.host if client else "unknown"

    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith(self._path_prefix):
            return await call_next(request)

        try:
            key = self._client_key(request)
            now = time.monotonic()
            hits = self._hits_store(request)[key]
            while hits and now - hits[0] > self._window_seconds:
                hits.popleft()

            if len(hits) >= self._max_requests:
                logger.warning(
                    "Rate limit exceeded: client=%s path=%s limit=%d/%ds",
                    key, request.url.path, self._max_requests, int(self._window_seconds),
                )
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": "RateLimitExceeded",
                        "message": "Too many requests. Please slow down and try again shortly.",
                    },
                    headers={"Retry-After": str(int(self._window_seconds))},
                )

            hits.append(now)
        except Exception:
            logger.warning("Rate limiter bookkeeping failed; allowing request through.", exc_info=True)

        return await call_next(request)


def reset_rate_limit_state(app) -> None:
    """Clear all recorded rate-limit hit history on `app`.

    Test-only helper (the real limiter has no legitimate reason to ever
    reset itself mid-process) - see tests/conftest.py's autouse fixture,
    which calls this before every test so one test's requests can never
    cause a later, unrelated test to see a spurious 429.
    """
    if hasattr(app.state, "rate_limit_hits"):
        app.state.rate_limit_hits.clear()


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Attach a short correlation ID to every request and log a single
    audit-trail line per request: method, path, status, duration.

    Never logs headers, query parameters, or the request/response body -
    those can contain a charity name, EIN, or other request content this
    project deliberately keeps out of logs (see app/core/logging.py's
    module docstring)."""

    async def dispatch(self, request: Request, call_next):
        request_id = uuid.uuid4().hex[:12]
        start = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = int((time.monotonic() - start) * 1000)
            logger.exception(
                "request_id=%s method=%s path=%s status=unhandled_error duration_ms=%d",
                request_id, request.method, request.url.path, duration_ms,
            )
            raise
        duration_ms = int((time.monotonic() - start) * 1000)
        logger.info(
            "request_id=%s method=%s path=%s status=%d duration_ms=%d",
            request_id, request.method, request.url.path, response.status_code, duration_ms,
        )
        response.headers["X-Request-ID"] = request_id
        return response
