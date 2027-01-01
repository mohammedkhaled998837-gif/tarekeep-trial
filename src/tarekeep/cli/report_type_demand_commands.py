"""What each type was asked for, month by month."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.type_demand import type_demand


@reports.command("type-demand")
@period_options("First day of the stretch.")
@click.option("--type", "type_code", default=None, help="Only one container type, by code.")
@csv_option
@click.pass_obj
def type_demand_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    type_code: str | None,
    out_path: str | None,
) -> None:
    """Issues per type per month, the newest month first."""
    since, until = report_period(context, since_text, until_text)
    found = type_demand(context.database.connection, since=since, until=until)
    if type_code is not None:
        found = tuple(item for item in found if item.type_code == type_code)
    rows = [(item.month, item.type_code, str(item.issues), str(item.quantity)) for item in found]
    months = {item.month for item in found}
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "TYPE", "ISSUES", "CONTAINERS"),
        csv_headers=("month", "type", "issues", "quantity"),
        empty=f"nothing was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{sum(item.quantity for item in found)} container(s) over {len(months)} month(s)",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "points": [item.payload() for item in found],
        },
    )
