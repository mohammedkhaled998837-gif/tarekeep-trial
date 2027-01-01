"""How long a count stays open from the first line to the close."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.count_turnaround import count_stretches


@reports.command("count-turnaround")
@period_options("First day a count was closed.")
@csv_option
@click.pass_obj
def count_turnaround_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Counts closed in the period, the longest stretch from opening to closing first."""
    since, until = report_period(context, since_text, until_text)
    found = count_stretches(context.database.connection, since=since, until=until)
    rows = [
        (
            item.session_id,
            item.where,
            item.opened_on.isoformat(),
            item.closed_on.isoformat(),
            str(item.days),
        )
        for item in found
    ]
    average = sum(item.days for item in found) / len(found) if found else 0.0
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("SESSION", "WHERE", "OPENED", "CLOSED", "DAYS"),
        csv_headers=("session", "where", "opened_on", "closed_on", "days"),
        empty=f"no count was closed between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} count(s) closed, {found[0].days} day(s) the longest stretch, "
            f"{average:.1f} on average",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "longest_days": found[0].days if found else 0,
            "average_days": average,
            "counts": [item.payload() for item in found],
        },
    )
