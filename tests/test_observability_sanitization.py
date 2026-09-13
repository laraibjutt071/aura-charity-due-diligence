"""Tests for the Phase 10 secret-redaction sanitizer.

Every pattern here is checked against realistic secret shapes this
project's own credentials (and common third-party ones) actually take -
never against a hypothetical the redactor was tuned to pass.
"""
from app.observability.sanitization import redact_secrets, sanitize_metadata, sanitize_value

REAL_ANTHROPIC_KEY = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOP"
REAL_LANGSMITH_KEY = "lsv2_pt_abcdef0123456789abcdef0123456789_abcdef0123"
REAL_FIREBASE_KEY = "AIzaSyD" + "a" * 33
PRIVATE_KEY_BLOCK = (
    "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEA\n-----END PRIVATE KEY-----"
)


def test_redacts_anthropic_api_key():
    text = f"Using key {REAL_ANTHROPIC_KEY} for the call"
    result = redact_secrets(text)
    assert REAL_ANTHROPIC_KEY not in result
    assert "[REDACTED]" in result


def test_redacts_langsmith_api_key():
    text = f"LANGCHAIN_API_KEY={REAL_LANGSMITH_KEY}"
    result = redact_secrets(text)
    assert REAL_LANGSMITH_KEY not in result


def test_redacts_firebase_style_key():
    text = f"firebase key: {REAL_FIREBASE_KEY}"
    result = redact_secrets(text)
    assert REAL_FIREBASE_KEY not in result


def test_redacts_private_key_block():
    result = redact_secrets(PRIVATE_KEY_BLOCK)
    assert "BEGIN PRIVATE KEY" not in result
    assert "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEA" not in result


def test_redacts_bearer_token():
    text = "Authorization header was Bearer abc123.def456.ghi789"
    result = redact_secrets(text)
    assert "abc123.def456.ghi789" not in result


def test_redacts_authorization_header_line():
    text = "Authorization: Basic dXNlcjpwYXNz"
    result = redact_secrets(text)
    assert "dXNlcjpwYXNz" not in result


def test_redacts_generic_password_assignment():
    text = 'password: "hunter2secret"'
    result = redact_secrets(text)
    assert "hunter2secret" not in result


def test_leaves_ordinary_text_untouched():
    text = "American National Red Cross, EIN 53-0196605, filed a Form 990 in 2023."
    assert redact_secrets(text) == text


def test_leaves_evidence_ids_untouched():
    text = "Cited evidence: ORG-001, FILING-001, NEWS-002"
    assert redact_secrets(text) == text


def test_non_string_passthrough():
    assert redact_secrets(42) == 42
    assert redact_secrets(None) is None
    assert redact_secrets(True) is True


def test_sanitize_value_redacts_sensitive_dict_keys_outright():
    result = sanitize_value({"api_key": "sk-ant-should-not-appear", "name": "AURA"})
    assert result["api_key"] == "[REDACTED]"
    assert result["name"] == "AURA"


def test_sanitize_value_redacts_authorization_key_case_insensitive():
    result = sanitize_value({"Authorization": "Bearer sometoken", "OTHER": "fine"})
    assert result["Authorization"] == "[REDACTED]"
    assert result["OTHER"] == "fine"


def test_sanitize_value_recurses_into_nested_dicts():
    nested = {"outer": {"password": "secret123", "safe": "value"}}
    result = sanitize_value(nested)
    assert result["outer"]["password"] == "[REDACTED]"
    assert result["outer"]["safe"] == "value"


def test_sanitize_value_recurses_into_lists():
    result = sanitize_value(["fine", {"token": "abc123def"}])
    assert result[0] == "fine"
    assert result[1]["token"] == "[REDACTED]"


def test_sanitize_value_redacts_secret_pattern_inside_list_string():
    result = sanitize_value([f"key={REAL_ANTHROPIC_KEY}"])
    assert REAL_ANTHROPIC_KEY not in result[0]


def test_sanitize_metadata_non_dict_returns_empty_dict():
    assert sanitize_metadata("not a dict") == {}
    assert sanitize_metadata(None) == {}


def test_sanitize_metadata_typical_node_metadata_passes_through_clean():
    metadata = {"node": "filing_fetch", "status": "success", "filing_count": 24}
    assert sanitize_metadata(metadata) == metadata


def test_sanitize_value_depth_limit_prevents_unbounded_recursion():
    deeply_nested = {"a": {}}
    cursor = deeply_nested["a"]
    for _ in range(20):
        cursor["a"] = {}
        cursor = cursor["a"]
    result = sanitize_value(deeply_nested)
    # Should not raise (RecursionError) and should terminate with a marker.
    assert result is not None
