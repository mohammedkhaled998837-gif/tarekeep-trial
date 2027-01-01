"""The table, closing lines and optional CSV shared by ledger reports."""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table

csv_option = click.option(
    "--out", "out_path", default=None, help="Write the rows to this CSV file."
)


def emit_lines(context: AppContext, payload: Mapping[str, object], lines: Sequence[str]) -> None:
    """Send the command's result to the selected output."""
    emit(Report(payload=dict(payload), lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def finish_report(
    context: AppContext,
    *,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    empty: str | None = None,
    closing: Sequence[str] = (),
    footer: Sequence[str] = (),
    payload: Mapping[str, object],
    out_path: str | None,
    csv_headers: Sequence[str],
) -> None:
    """Show the empty sentence or a separated summary, then any unconditional totals."""
    lines = table(headers, rows)
    if not rows and empty is not None:
        lines.append(empty)
    elif closing:
        lines.append("")
        lines.extend(closing)
    lines.extend(footer)
    if out_path is not None:
        target = write_csv(out_path, headers=csv_headers, rows=rows)
        payload = {**payload, "written": str(target)}
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit_lines(context, payload, lines)
