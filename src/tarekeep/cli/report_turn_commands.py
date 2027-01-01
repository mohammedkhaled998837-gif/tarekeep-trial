"""How long containers stay out, by type."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import trailing_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.turn_time import turn_times


@reports.command("turn-time")
@click.option(
    "--since", "since_text", default=None, help="First day; three months back by default."
)
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@csv_option
@click.pass_obj
def turn_time(
    context: AppContext, since_text: str | None, until_text: str | None, out_path: str | None
) -> None:
    """How many days a container of each type is out before it comes back."""
    since, until = trailing_period(context, since_text, until_text, days=90)
    found = turn_times(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.returned),
            f"{item.average_days:.1f}",
            str(item.longest_days),
            str(item.still_out),
            str(item.oldest_days),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "RETURNED", "AVG DAYS", "LONGEST", "STILL OUT", "OLDEST"),
        csv_headers=("type", "name", "returned", "average_days", "longest", "still_out", "oldest"),
        closing=(
            f"{len(found)} type(s) read over {since.isoformat()}..{until.isoformat()}"
            if found
            else f"nothing came back and nothing is out over {since}..{until}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "types": [item.payload() for item in found],
        },
    )
