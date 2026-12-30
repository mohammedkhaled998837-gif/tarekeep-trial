"""Writing one rendered page to the file the caller asked for."""

from __future__ import annotations

from pathlib import Path


def write_page(target_path: str, body: str) -> Path:
    """Write a rendered page and hand back where it landed."""
    target = Path(target_path)
    target.write_text(body, encoding="utf-8")
    return target
