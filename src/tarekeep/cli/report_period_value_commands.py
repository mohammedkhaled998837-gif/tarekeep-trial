"""What each closed period held when it was closed."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.period_value import period_values
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("closed-periods")
@click.option("--limit", type=int, default=24, show_default=True, help="How many periods to read.")
@csv_option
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
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PERIOD", "CLOSED", "BY", "MOVES", "CONTAINERS", "NET", "STATEMENTS", "STATE"),
        csv_headers=(
            "period",
            "closed_on",
            "closed_by",
            "movements",
            "containers",
            "net",
            "statements",
            "state",
        ),
        closing=(
            f"{len(found)} closed period(s) read" if found else "no period has been closed yet",
        ),
        payload={
            "periods": [item.payload() for item in found],
            "count": len(found),
        },
    )
