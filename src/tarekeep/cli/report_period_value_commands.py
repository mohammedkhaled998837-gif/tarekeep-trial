"""What each closed period held when it was closed."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.period_value import period_values
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("closed-periods")
@click.option("--limit", type=int, default=24, show_default=True, help="How many periods to read.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def closed_periods_report(context: AppContext, limit: int, out_path: str | None) -> None:
    """The closed periods, newest first, with what each one came to."""
    if limit < 1:
        raise InputError("limit must be at least 1", code="input.limit_too_small")
    found = period_values(context.database.connection, limit=limit)
    rows = [
        (
            f"{item.period_start.isoformat()}..{item.period_end.isoformat()}",
            item.closed_on.isoformat(),
            item.closed_by,
            str(item.movements),
            str(item.quantity),
            format_cents(item.net_cents),
            str(item.statements),
            "reopened" if item.reopened else "-",
        )
        for item in found
    ]
    lines = list(
        table(("PERIOD", "CLOSED", "BY", "MOVES", "CONTAINERS", "NET", "STATEMENTS", "STATE"), rows)
    )
    lines.append("")
    lines.append(
        f"{len(found)} closed period(s) read" if found else "no period has been closed yet"
    )
    payload: dict[str, object] = {
        "periods": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=(
                "period",
                "closed_on",
                "closed_by",
                "movements",
                "containers",
                "net",
                "statements",
                "state",
            ),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
