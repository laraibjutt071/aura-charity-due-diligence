"""Phase 11: controlled Model Context Protocol (MCP) tool integration.

This package is a thin, safety-first EXTENSION layer over AURA's
existing deterministic services - it never replaces them, never decides
a verdict, a retry, or an identity match, and AURA's core investigation
works identically whether this package is enabled, disabled,
misconfigured, or entirely removed. See PHASE_11_REPORT.md for the full
architecture and security rationale.
"""
