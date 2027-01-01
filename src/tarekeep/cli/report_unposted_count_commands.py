"""Counts that were opened and never posted."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.unposted_counts import unposted_counts


@reports.command("unposted-counts")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the sessions that have been waiting at least this many days.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@csv_option
@click.pass_obj
def unposted_count_report(
    context: AppContext,
    over_days: int | None,
    as_of_text: str | None,
    out_path: str | None,
) -> None:
    """Count sessions the ledger is still waiting on, the oldest first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = [
        session
        for session in unposted_counts(context.database.connection, on=on)
        if over_days is None or session.age_days(on) >= over_days
    ]
    rows = [
        (
            session.session_id,
            session.where,
            session.status,
            session.opened_on.isoformat(),
            str(session.age_days(on)),
            str(session.lines),
            str(session.variance),
        )
        for session in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("SESSION", "WHERE", "STATUS", "OPENED", "DAYS", "LINES", "VARIANCE"),
        csv_headers=("session", "where", "status", "opened", "days", "lines", "variance"),
        empty="every count has been posted",
        closing=(f"{len(found)} session(s) waiting on {on.isoformat()}",),
        payload={
            "as_of": on.isoformat(),
            "count": len(found),
            "variance": sum(session.variance for session in found),
            "sessions": [session.payload(on) for session in found],
        },
    )
