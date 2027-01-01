"""Periods that were closed and then opened again."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.reopened_periods import reopened_periods


@reports.command("reopened-periods")
@csv_option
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
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PERIOD", "CLOSED", "BY", "REOPENED", "BY", "WHY"),
        csv_headers=("period", "closed", "closed_by", "reopened", "reopened_by", "reason"),
        empty="no closed period has been opened again",
        closing=(f"{len(found)} reopen(s) on the book",),
        payload={
            "count": len(found),
            "periods": [item.payload() for item in found],
        },
    )
