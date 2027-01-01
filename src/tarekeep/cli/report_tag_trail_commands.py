"""Labels put on and taken off customers in a period."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.tag_trail import tag_trail


@reports.command("tag-trail")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def tag_trail_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Label changes in the period, the newest first."""
    since, until = report_period(context, since_text, until_text)
    found = tag_trail(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.tag,
            "added" if item.added else "removed",
            item.on.isoformat(),
            item.actor_name,
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "LABEL", "CHANGE", "DAY", "BY"),
        csv_headers=("party", "label", "change", "day", "actor"),
        empty=f"no label changed between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{len(found)} label change(s), {sum(1 for item in found if item.added)} added",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "changes": [item.payload() for item in found],
        },
    )
