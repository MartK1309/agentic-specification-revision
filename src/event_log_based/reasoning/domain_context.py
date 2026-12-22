"""Provide the domain-context block for the prompt_injection method."""

from __future__ import annotations
import functools
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DEFAULT_PATH = os.path.join(_ROOT, "docs", "grounding", "care_protocol_table17_v1.md")

_path = DEFAULT_PATH


def set_path(path: str) -> None:
    global _path
    if not os.path.exists(path):
        raise FileNotFoundError(f"domain context document not found: {path}")
    _path = path
    _read.cache_clear()


@functools.lru_cache(maxsize=4)
def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read().strip()


def get_domain_context() -> str:
    """Read and return the domain-context text for the current run."""
    return _read(_path)
