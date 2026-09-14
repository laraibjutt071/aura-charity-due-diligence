"""Tests for the Phase 11 closed MCP tool allowlist (app/mcp/registry.py)."""

from app.mcp.registry import APPROVED_TOOLS, get_tool_descriptor, list_public_tool_metadata
from app.mcp.schemas import SourceVerificationInput, SourceVerificationOutput


def test_approved_tool_is_accepted():
    descriptor = get_tool_descriptor("verify_source_url")
    assert descriptor is not None
    assert descriptor.name == "verify_source_url"


def test_unknown_tool_name_rejected():
    assert get_tool_descriptor("delete_all_files") is None


def test_unknown_tool_name_with_injection_style_payload_rejected():
    assert get_tool_descriptor("verify_source_url; rm -rf /") is None


def test_empty_tool_name_rejected():
    assert get_tool_descriptor("") is None


def test_disabled_tool_is_rejected(monkeypatch):
    import app.mcp.registry as registry_module

    disabled_descriptor = APPROVED_TOOLS["verify_source_url"].model_copy(update={"enabled": False})
    monkeypatch.setitem(registry_module.APPROVED_TOOLS, "verify_source_url", disabled_descriptor)

    assert registry_module.get_tool_descriptor("verify_source_url") is None


def test_registry_is_a_closed_hardcoded_set():
    assert set(APPROVED_TOOLS.keys()) == {"verify_source_url", "verify_profile_url"}


def test_every_registered_tool_has_a_risk_classification():
    for descriptor in APPROVED_TOOLS.values():
        assert descriptor.risk == "read_only"


def test_every_registered_tool_has_input_and_output_schemas():
    descriptor = get_tool_descriptor("verify_source_url")
    assert descriptor.input_schema is SourceVerificationInput
    assert descriptor.output_schema is SourceVerificationOutput


def test_tool_schema_is_available_as_json_schema():
    descriptor = get_tool_descriptor("verify_source_url")
    schema = descriptor.input_schema.model_json_schema()
    assert schema["type"] == "object"
    assert "url" in schema["properties"]


def test_public_tool_metadata_excludes_internal_details():
    metadata = list_public_tool_metadata()
    assert len(metadata) == 2
    for entry in metadata:
        assert set(entry.keys()) == {"name", "description", "risk", "enabled"}
        # Never leaks the server transport/connection details.
        assert "server_name" not in entry
        assert "input_schema" not in entry
        assert "output_schema" not in entry


def test_approved_profile_tool_is_accepted():
    descriptor = get_tool_descriptor("verify_profile_url")
    assert descriptor is not None
    assert descriptor.name == "verify_profile_url"
    assert descriptor.input_schema is SourceVerificationInput
    assert descriptor.output_schema is SourceVerificationOutput


def test_public_tool_metadata_reflects_actual_registry():
    metadata = list_public_tool_metadata()
    assert metadata[0]["name"] == "verify_source_url"
    assert metadata[0]["enabled"] is True
