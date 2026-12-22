"""Shared JSON file writing helper."""

from __future__ import annotations
import json
import os

def write_json(data, path: str | os.PathLike[str]) -> None:
    """Write data as indented JSON to path."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def read_json(path: str | os.PathLike[str]):
    """Read JSON data from path."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)
