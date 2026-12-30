"""Presentation: one payload per command, rendered as text or JSON.

Commands build a :class:`Report` and nothing else; this module decides how it
looks. The JSON form is the stable contract for scripts, the text form is what
an operator reads at a counter.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, TextIO


@dataclass(frozen=True)
class Report:
    """What one command produced: a machine payload and human lines."""

    payload: dict[str, Any]
    lines: tuple[str, ...] = field(default=())


def emit(report: Report, *, as_json: bool, out: TextIO) -> None:
    """Write a report in the requested form."""
    if as_json:
        out.write(json.dumps(report.payload, indent=2, sort_keys=True) + "\n")
        return
    for line in report.lines:
        out.write(line + "\n")


def table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Render rows as an aligned table with a ruled header."""
    if not rows:
        return ["(nothing to show)"]
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines = [_join(headers, widths), _join(["-" * width for width in widths], widths)]
    lines.extend(_join(row, widths) for row in rows)
    return lines


def _join(cells: Sequence[str], widths: Sequence[int]) -> str:
    return "  ".join(cell.ljust(width) for cell, width in zip(cells, widths, strict=True)).rstrip()


def yes_no(value: bool) -> str:
    """Render a flag the way an operator scans it."""
    return "yes" if value else "no"
