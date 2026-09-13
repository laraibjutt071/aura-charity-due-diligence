"""Tests for Phase 11 MCP input/output schemas - strict validation of
both directions (RULE: never blindly trust MCP input or output)."""
import pytest
from pydantic import ValidationError

from app.mcp.schemas import MCPProvenance, SourceVerificationInput, SourceVerificationOutput


# --- Input validation ---

def test_valid_input_accepted():
    parsed = SourceVerificationInput(url="https://projects.propublica.org/file.pdf")
    assert parsed.url == "https://projects.propublica.org/file.pdf"
    assert parsed.label == "filing_document"


def test_input_missing_required_field_rejected():
    with pytest.raises(ValidationError):
        SourceVerificationInput()


def test_input_non_https_url_rejected():
    with pytest.raises(ValidationError):
        SourceVerificationInput(url="http://projects.propublica.org/file.pdf")


def test_input_non_url_string_rejected():
    with pytest.raises(ValidationError):
        SourceVerificationInput(url="definitely not a url")


def test_input_empty_url_rejected():
    with pytest.raises(ValidationError):
        SourceVerificationInput(url="")


def test_input_oversized_url_rejected():
    oversized = "https://projects.propublica.org/" + "a" * 3000
    with pytest.raises(ValidationError):
        SourceVerificationInput(url=oversized)


def test_input_oversized_label_rejected():
    with pytest.raises(ValidationError):
        SourceVerificationInput(url="https://projects.propublica.org/file.pdf", label="x" * 100)


def test_input_unexpected_field_type_rejected():
    with pytest.raises(ValidationError):
        SourceVerificationInput(url=12345)


def test_input_extra_unexpected_fields_rejected_or_ignored():
    """Either strict-rejects extras or ignores them - either is safe, as
    long as an extra field can never smuggle new behavior; confirm the
    known fields are still exactly as expected regardless."""
    parsed = SourceVerificationInput(
        url="https://projects.propublica.org/file.pdf", unexpected_field="anything"
    )
    assert parsed.url == "https://projects.propublica.org/file.pdf"
    assert not hasattr(parsed, "unexpected_field")


# --- Output validation ---

def test_valid_output_accepted():
    output = SourceVerificationOutput(
        url="https://projects.propublica.org/file.pdf", domain="projects.propublica.org",
        allowed=True, reason="ok", checked_at="2026-09-13T00:00:00Z",
    )
    assert output.allowed is True


def test_output_missing_required_field_rejected():
    with pytest.raises(ValidationError):
        SourceVerificationOutput(url="https://x", domain="x", allowed=True, reason="ok")  # missing checked_at


def test_output_wrong_type_for_allowed_field_rejected():
    with pytest.raises(ValidationError):
        SourceVerificationOutput(
            url="https://x", domain="x", allowed="yes-definitely", reason="ok", checked_at="2026-09-13T00:00:00Z",
        )


def test_output_malformed_completely_rejected():
    with pytest.raises(ValidationError):
        SourceVerificationOutput(**{"garbage": "data"})


# --- Provenance ---

def test_provenance_requires_known_tool_name():
    with pytest.raises(ValidationError):
        MCPProvenance(
            mcp_server="aura-local-mcp-server", tool_name="some_unapproved_tool",
            retrieved_at="2026-09-13T00:00:00Z", source="https://x",
        )


def test_provenance_valid_construction():
    provenance = MCPProvenance(
        mcp_server="aura-local-mcp-server", tool_name="verify_source_url",
        retrieved_at="2026-09-13T00:00:00Z", source="https://projects.propublica.org/file.pdf",
    )
    assert provenance.evidence_type == "source_verification"
