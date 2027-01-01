"""Which days of the week the yard actually works."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.weekday_load import weekday_load


@reports.command("weekday-load")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def weekday_load_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Issues and returns per weekday over the period, the busiest day first."""
    since, until = report_period(context, since_text, until_text)
    found = weekday_load(context.database.connection, since=since, until=until)
    rows = [
        (
            item.weekday,
            str(item.issues),
            str(item.issued),
            str(item.returns),
            str(item.returned),
            str(item.movements),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("WEEKDAY", "ISSUES", "ISSUED", "RETURNS", "RETURNED", "MOVEMENTS"),
        csv_headers=("weekday", "issues", "issued", "returns", "returned", "movements"),
        empty=(
            f"nothing was issued or returned between {since.isoformat()} and {until.isoformat()}"
        ),
        closing=(
            f"{sum(item.movements for item in found)} movement(s) over "
            f"{since.isoformat()}..{until.isoformat()}, busiest {found[0].weekday}",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "movements": sum(item.movements for item in found),
            "weekdays": [item.payload() for item in found],
        },
    )
