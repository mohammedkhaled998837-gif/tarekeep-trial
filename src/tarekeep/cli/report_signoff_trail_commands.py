"""Who signed off what in a period."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.signoff_trail import signoff_trail


@reports.command("signoff-trail")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def signoff_trail_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """What each actor posted, issued, closed or reopened in the period."""
    since, until = report_period(context, since_text, until_text)
    found = signoff_trail(context.database.connection, since=since, until=until)
    labels = sorted({label for item in found for label in item.counts})
    rows = [
        (
            item.actor_name,
            item.role,
            *[str(item.counts.get(label, 0)) for label in labels],
            str(item.total),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("ACTOR", "ROLE", *labels, "TOTAL"),
        csv_headers=("actor", "role", *labels, "total"),
        empty=(f"nobody signed anything off between {since.isoformat()} and {until.isoformat()}"),
        closing=(
            f"{len(found)} actor(s), {sum(item.total for item in found)} sign-off(s) over "
            f"{since.isoformat()}..{until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "labels": labels,
            "actors": [item.payload() for item in found],
        },
    )
