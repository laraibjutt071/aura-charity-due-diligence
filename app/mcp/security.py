"""SSRF protection and domain allowlisting for Phase 11 MCP tools.

Every MCP tool that touches a URL supplied by (or derived from)
already-collected evidence goes through `assert_url_is_safe()` before
any network operation is attempted. This never trusts a naive substring
check - it parses the URL into structured components (scheme, hostname,
port) and validates each one independently, exactly as
STEP 10 of the Phase 11 spec requires.

Nothing here ever fetches an arbitrary URL: the domain allowlist
(`ALLOWED_SOURCE_DOMAINS`) is a small, closed, hardcoded set of
already-trusted evidence-source domains this project already cites
(ProPublica's own document-hosting domains) - never user-controllable,
never read from a request body, never expanded at runtime.
"""
import ipaddress
import socket
from urllib.parse import urlparse

from app.core.errors import MCPSecurityError

# Closed allowlist: the only domains AURA's MCP source-verification tool
# will ever consider "approved." This mirrors the domains Phase 3's own
# ProPublica filing evidence already cites for `document_url` - MCP does
# not expand what AURA trusts, it only re-verifies it independently.
ALLOWED_SOURCE_DOMAINS = frozenset(
    {
        "projects.propublica.org",
        "www.propublica.org",
        "propublica.org",
    }
)

_ALLOWED_SCHEMES = frozenset({"https"})


def _is_private_or_reserved(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


# Known cloud-metadata endpoints - always blocked outright, even though
# 169.254.169.254 is already covered by `is_link_local` above; listed
# explicitly for clarity and defense-in-depth against future refactors.
_BLOCKED_HOSTNAMES = frozenset({"metadata.google.internal", "localhost"})


def assert_url_is_safe(url: str) -> None:
    """Raise MCPSecurityError unless `url` is a safe, allowlisted HTTPS
    URL to an approved evidence-source domain.

    Checks, in order:
      1. The URL parses at all, and has a hostname.
      2. The scheme is exactly `https` (never `http`, `file`, `ftp`,
         `gopher`, `data`, or anything else).
      3. The URL carries no embedded userinfo (`user:pass@host`), a
         classic SSRF/credential-smuggling vector.
      4. The hostname is not a known-blocked name (`localhost`, cloud
         metadata hosts) and is not itself an IP literal in a private/
         loopback/link-local/reserved/multicast range.
      5. The hostname resolves (via DNS) only to public IP addresses -
         blocks DNS-rebinding attempts where a public-looking hostname
         actually points at an internal address. A resolution failure
         is treated as unsafe (fails closed, never open).
      6. The hostname is exactly one of `ALLOWED_SOURCE_DOMAINS` (or a
         subdomain of one) - the actual allowlist enforcement.
    """
    try:
        parsed = urlparse(url)
    except Exception as exc:
        raise MCPSecurityError(log_detail=f"unparseable URL: {exc}") from exc

    if not parsed.hostname:
        raise MCPSecurityError(log_detail="URL has no hostname")

    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise MCPSecurityError(log_detail=f"disallowed scheme: {parsed.scheme!r}")

    if parsed.username or parsed.password:
        raise MCPSecurityError(log_detail="URL contains embedded credentials")

    hostname = parsed.hostname.lower()

    if hostname in _BLOCKED_HOSTNAMES:
        raise MCPSecurityError(log_detail=f"blocked hostname: {hostname}")

    if _is_private_or_reserved(hostname):
        raise MCPSecurityError(log_detail=f"hostname is a private/reserved IP literal: {hostname}")

    if not (hostname in ALLOWED_SOURCE_DOMAINS or any(hostname.endswith(f".{d}") for d in ALLOWED_SOURCE_DOMAINS)):
        raise MCPSecurityError(log_detail=f"domain not in allowlist: {hostname}")

    try:
        resolved_addresses = {info[4][0] for info in socket.getaddrinfo(hostname, None)}
    except (socket.gaierror, socket.timeout, OSError) as exc:
        # Fail closed: an unresolvable hostname is never treated as safe,
        # even though it already passed the allowlist check above.
        raise MCPSecurityError(log_detail=f"hostname did not resolve: {exc}") from exc

    for address in resolved_addresses:
        if _is_private_or_reserved(address):
            raise MCPSecurityError(
                log_detail=f"hostname {hostname} resolves to a private/reserved address: {address}"
            )
