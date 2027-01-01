"""How long the serial-tracked stock lasts."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.serial_lifetime import serial_lifetime


@reports.command("serial-lifetime")
@period_options("First day a serial was retired.")
@csv_option
@click.pass_obj
def serial_lifetime_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """How long the serials retired in the period served, per container type."""
    since, until = report_period(context, since_text, until_text)
    found = serial_lifetime(context.database.connection, since=since, until=until)
    rows = [
        (item.type_code, item.type_name, str(item.retired), f"{item.average_days:.1f}")
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "RETIRED", "AVERAGE DAYS"),
        csv_headers=("type", "name", "retired", "average_days"),
        empty=f"no serial was retired between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{sum(item.retired for item in found)} serial(s) retired in the period",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "retired": sum(item.retired for item in found),
            "types": [item.payload() for item in found],
        },
    )
