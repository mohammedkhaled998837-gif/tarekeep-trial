"""Stock the ledger moved without a container changing hands."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.adjustments import adjustments


@reports.command("adjustments")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def adjustment_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Every adjustment in the period, the biggest move first, with who signed it."""
    since, until = report_period(context, since_text, until_text)
    reading = adjustments(context.database.connection, since=since, until=until)
    rows = [
        (
            item.movement_id,
            item.type_code,
            item.on.isoformat(),
            f"{item.delta:+d}",
            item.actor_name,
            item.note or "-",
        )
        for item in reading.adjustments
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MOVEMENT", "TYPE", "DAY", "DELTA", "SIGNED BY", "WHY"),
        csv_headers=("movement", "type", "day", "delta", "actor", "note"),
        empty=(f"no adjustment was written between {since.isoformat()} and {until.isoformat()}"),
        closing=(
            f"{len(rows)} adjustment(s), {reading.delta:+d} container(s) on the book over "
            f"{since.isoformat()}..{until.isoformat()}",
        ),
        payload=reading.payload(),
    )
