"""What each type took in, sent out and lost over a period."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.type_flow import type_flow


@reports.command("type-flow")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def type_flow_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """In, out, back and gone per container type over the period."""
    since, until = report_period(context, since_text, until_text)
    found = type_flow(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.came_in),
            str(item.went_out),
            str(item.came_back),
            str(item.left),
            f"{item.net:+d}",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "IN", "OUT", "BACK", "GONE", "NET"),
        csv_headers=("type", "name", "came_in", "went_out", "came_back", "left", "net"),
        empty=f"nothing moved between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{len(found)} type(s) moved over {since.isoformat()}..{until.isoformat()}",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "types": [item.payload() for item in found],
        },
    )
