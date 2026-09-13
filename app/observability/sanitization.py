"""Deterministic secret redaction for Phase 10 observability.

Applied to every piece of metadata AURA ever hands to LangSmith - trace
inputs, trace outputs, and top-level run metadata alike - as the last
line of defense before anything leaves the process. This is intentionally
conservative pattern-matching (the same spirit as the security greps used
throughout this project's own test suite since Phase 6), not a general
PII classifier: it catches the concrete, checkable secret shapes this
project's own credentials take, plus generic API-key/bearer/password/
private-key patterns a future integration might introduce.
"""
import re
from typing import Any

_REDACTED = "[REDACTED]"

# Order matters: more specific patterns first so a generic pattern doesn't
# partially mask a more specific one's own replacement.
_SECRET_PATTERNS: list[re.Pattern] = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]+"),  # Anthropic API keys
    re.compile(r"lsv2_(?:pt|sk)_[A-Za-z0-9]+"),  # LangSmith API keys
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),  # Firebase/Google API keys
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+"),
    re.compile(r"(?i)authorization\s*:\s*.+"),
    re.compile(r"(?i)\b(?:api[_-]?key|apikey|token|secret|password|passwd)\b\s*[:=]\s*['\"]?[^\s'\",}]+"),
]

# Dict keys whose entire value is always redacted outright, regardless of
# shape - covers structured metadata (e.g. `{"authorization": "..."}")
# that free-text pattern matching alone might miss.
_SENSITIVE_KEY_SUBSTRINGS = (
    "api_key", "apikey", "authorization", "bearer", "token", "secret",
    "password", "passwd", "private_key", "credential", "cookie",
)


def redact_secrets(text: Any) -> Any:
    """Redact obvious secret patterns from a string. Non-strings pass through."""
    if not isinstance(text, str):
        return text
    redacted = text
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub(_REDACTED, redacted)
    return redacted


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(marker in lowered for marker in _SENSITIVE_KEY_SUBSTRINGS)


def sanitize_value(value: Any, *, _depth: int = 0) -> Any:
    """Recursively sanitize a value for safe inclusion in a trace payload.

    Strings are pattern-redacted; dicts have sensitive keys redacted
    outright and remaining values recursed into; lists/tuples are
    recursed into element-wise. Depth is capped defensively - this
    function is only ever meant to run over small, already-compact
    metadata dicts (see tracing.py), never a raw LangGraph state.
    """
    if _depth > 6:
        return "[TRUNCATED]"
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, dict):
        return {
            key: (_REDACTED if _is_sensitive_key(str(key)) else sanitize_value(val, _depth=_depth + 1))
            for key, val in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [sanitize_value(item, _depth=_depth + 1) for item in value]
    return value


def sanitize_metadata(metadata: dict) -> dict:
    """Sanitize a flat-ish metadata dict before it is sent to LangSmith."""
    if not isinstance(metadata, dict):
        return {}
    return sanitize_value(metadata)
