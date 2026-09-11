"""Structured, production-friendly logging setup for AURA.

Secrets (API keys, tokens) and full prompt/response bodies must never be
passed to these loggers. Callers should log status/shape, not content.
"""
import logging
import sys
from functools import lru_cache

_CONFIGURED = False


def configure_logging(level: str = "INFO") -> None:
    """Configure the root AURA logger once per process."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S%z",
        )
    )

    root_logger = logging.getLogger("aura")
    root_logger.setLevel(level.upper())
    root_logger.addHandler(handler)
    root_logger.propagate = False

    _CONFIGURED = True


@lru_cache
def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger under the 'aura' hierarchy."""
    if not _CONFIGURED:
        configure_logging()
    return logging.getLogger(f"aura.{name}")
