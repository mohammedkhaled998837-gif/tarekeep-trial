"""How long a count sits between closing and being posted."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.count_post_lag import count_post_lags


@reports.command("count-post-lag")
@period_options("First day a count was posted.")
@csv_option
@click.pass_obj
def count_post_lag_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Counts posted in the period, the longest wait between closing and posting first."""
    since, until = report_period(context, since_text, until_text)
    found = count_post_lags(context.database.connection, since=since, until=until)
    rows = [
        (
            item.session_id,
            item.where,
            item.closed_on.isoformat(),
            item.posted_on.isoformat(),
            str(item.days),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("SESSION", "WHERE", "CLOSED", "POSTED", "DAYS"),
        csv_headers=("session", "where", "closed_on", "posted_on", "days"),
        empty=f"no count was posted between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{len(found)} count(s), {found[0].days} day(s) the longest wait before posting",)
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "longest_days": found[0].days if found else 0,
            "counts": [item.payload() for item in found],
        },
    )
