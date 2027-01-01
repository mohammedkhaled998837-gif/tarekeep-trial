"""What the posted counts found, container type by container type."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.count_variance import variance_by_type


@reports.command("count-variance")
@period_options("First day the counts were posted.")
@csv_option
@click.pass_obj
def count_variance_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """What the posted counts found against the ledger, per container type."""
    since, until = report_period(context, since_text, until_text)
    found = variance_by_type(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.sessions),
            str(item.expected),
            str(item.counted),
            f"{item.variance:+d}",
        )
        for item in found
    ]
    variance = sum(item.variance for item in found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "COUNTS", "EXPECTED", "COUNTED", "VARIANCE"),
        csv_headers=("type", "name", "sessions", "expected", "counted", "variance"),
        empty=f"no count was posted between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{variance:+d} container(s) against the ledger "
            f"over {since.isoformat()}..{until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "variance": variance,
            "types": [item.payload() for item in found],
        },
    )
