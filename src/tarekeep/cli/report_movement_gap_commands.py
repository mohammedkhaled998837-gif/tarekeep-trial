"""Days in a stretch with nothing written down."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.movement_gaps import movement_gaps


@reports.command("movement-gaps")
@period_options("First day of the stretch.")
@csv_option
@click.pass_obj
def movement_gap_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """The days in the stretch with no movement on them, the earliest first."""
    since, until = report_period(context, since_text, until_text)
    reading = movement_gaps(context.database.connection, since=since, until=until)
    rows = [(gap.on.isoformat(), gap.weekday) for gap in reading.gaps]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("DAY", "WEEKDAY"),
        csv_headers=("day", "weekday"),
        empty=(f"something moved on every day between {since.isoformat()} and {until.isoformat()}"),
        closing=(
            f"{len(reading.gaps)} quiet day(s) of {reading.days} over "
            f"{since.isoformat()}..{until.isoformat()}",
        ),
        payload=reading.payload(),
    )
