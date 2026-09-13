"""Tests for Phase 11 MCP SSRF protection (app/mcp/security.py).

Most tests mock `socket.getaddrinfo` so they are deterministic and never
depend on real network/DNS availability - the one exception is a single
test confirming a real allowlisted domain actually resolves, mirroring
this project's "one live check, many mocked ones" convention.
"""
import socket

import pytest

from app.core.errors import MCPSecurityError
from app.mcp.security import ALLOWED_SOURCE_DOMAINS, assert_url_is_safe


def _mock_resolves_to(monkeypatch, ip: str):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)


def _mock_resolution_fails(monkeypatch):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        raise socket.gaierror("name resolution failed")

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)


# --- Happy path ---

def test_allowlisted_domain_resolving_to_public_ip_is_allowed(monkeypatch):
    _mock_resolves_to(monkeypatch, "104.16.1.1")
    assert_url_is_safe("https://projects.propublica.org/nonprofits/some/filing.pdf")


def test_allowlisted_apex_domain_subdomain_is_allowed(monkeypatch):
    _mock_resolves_to(monkeypatch, "104.16.1.1")
    assert_url_is_safe("https://www.propublica.org/some/path")


# --- Scheme enforcement ---

def test_http_scheme_rejected(monkeypatch):
    _mock_resolves_to(monkeypatch, "104.16.1.1")
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("http://projects.propublica.org/file.pdf")


def test_file_scheme_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("file:///etc/passwd")


def test_ftp_scheme_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("ftp://projects.propublica.org/file.pdf")


def test_data_scheme_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("data:text/plain;base64,aGVsbG8=")


def test_gopher_scheme_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("gopher://projects.propublica.org/file.pdf")


# --- Domain allowlist ---

def test_arbitrary_domain_rejected(monkeypatch):
    _mock_resolves_to(monkeypatch, "93.184.216.34")
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://evil.example.com/file.pdf")


def test_lookalike_domain_rejected(monkeypatch):
    """A domain that merely CONTAINS the allowlisted name must still be
    rejected - e.g. "propublica.org.evil.com" or "notpropublica.org"."""
    _mock_resolves_to(monkeypatch, "93.184.216.34")
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://propublica.org.evil.com/file.pdf")


def test_similarly_named_domain_without_dot_separator_rejected(monkeypatch):
    _mock_resolves_to(monkeypatch, "93.184.216.34")
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://notpropublica.org/file.pdf")


# --- SSRF: localhost / loopback / private / link-local / metadata ---

def test_localhost_hostname_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://localhost/file.pdf")


def test_loopback_ip_literal_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://127.0.0.1/file.pdf")


def test_ipv6_loopback_literal_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://[::1]/file.pdf")


def test_private_ipv4_literal_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://192.168.1.1/file.pdf")


def test_private_ipv4_10_range_literal_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://10.0.0.5/file.pdf")


def test_link_local_metadata_ip_rejected():
    """169.254.169.254 is the AWS/GCP/Azure cloud metadata endpoint."""
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://169.254.169.254/latest/meta-data/")


def test_metadata_google_internal_hostname_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://metadata.google.internal/computeMetadata/v1/")


def test_dns_rebinding_to_private_ip_rejected(monkeypatch):
    """An allowlisted-LOOKING hostname that actually resolves to a
    private address must still be rejected - the allowlist check alone
    is not sufficient defense against DNS rebinding."""
    _mock_resolves_to(monkeypatch, "10.0.0.1")
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://projects.propublica.org/file.pdf")


def test_unresolvable_hostname_fails_closed(monkeypatch):
    _mock_resolution_fails(monkeypatch)
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://projects.propublica.org/file.pdf")


# --- Malformed / no hostname ---

def test_url_with_no_hostname_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https:///no-host-here")


def test_embedded_credentials_rejected(monkeypatch):
    _mock_resolves_to(monkeypatch, "104.16.1.1")
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("https://user:pass@projects.propublica.org/file.pdf")


def test_completely_malformed_url_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("not a url at all")


def test_empty_string_rejected():
    with pytest.raises(MCPSecurityError):
        assert_url_is_safe("")


# --- Allowlist is a closed, hardcoded set ---

def test_allowlist_is_small_and_hardcoded():
    assert ALLOWED_SOURCE_DOMAINS == {"projects.propublica.org", "www.propublica.org", "propublica.org"}


# --- One real, live DNS resolution check ---

def test_real_allowlisted_domain_actually_resolves_live():
    """The one live check in this file (no mock) - confirms
    projects.propublica.org is a genuinely resolvable public domain,
    consistent with this project's live-verification convention. Skips
    gracefully if this environment has no network access."""
    try:
        assert_url_is_safe("https://projects.propublica.org/nonprofits/organizations/530196605")
    except MCPSecurityError as exc:
        if "did not resolve" in (exc.log_detail or ""):
            pytest.skip("No network access in this environment to resolve a real domain.")
        raise
