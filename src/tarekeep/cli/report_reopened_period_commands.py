"""Periods that were closed and then opened again."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.reopened_periods import reopened_periods


@reports.command("reopened-periods")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def reopened_period_report(context: AppContext, out_path: str | None) -> None:
    """Every close that was lifted, the newest reopen first, with who and why."""
    found = reopened_periods(context.database.connection)
    rows = [
        (
            f"{item.period_start.isoformat()}..{item.period_end.isoformat()}",
            item.closed_on.isoformat(),
            item.closed_by,
            item.reopened_on.isoformat(),
            item.reopened_by,
            item.reason or "-",
        )
        for item in found
    ]
    lines = list(table(("PERIOD", "CLOSED", "BY", "REOPENED", "BY", "WHY"), rows))
    if not rows:
        lines.append("no closed period has been opened again")
    else:
        lines.append("")
        lines.append(f"{len(found)} reopen(s) on the book")
    payload: dict[str, object] = {
        "count": len(found),
        "periods": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("period", "closed", "closed_by", "reopened", "reopened_by", "reason"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
