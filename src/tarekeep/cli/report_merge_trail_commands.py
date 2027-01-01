"""Duplicate customers folded into one."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.merge_trail import merge_trail


@reports.command("merge-trail")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def merge_trail_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Merges recorded in the period, the newest first, with the code that disappeared."""
    since, until = report_period(context, since_text, until_text)
    found = merge_trail(context.database.connection, since=since, until=until)
    rows = [
        (
            item.source_code,
            item.source_name,
            item.target_code,
            item.on.isoformat(),
            item.actor_name,
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("FOLDED IN", "NAME", "INTO", "DAY", "BY"),
        csv_headers=("source", "source_name", "target", "day", "actor"),
        empty=f"no customer was merged between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{len(found)} merge(s) over {since.isoformat()}..{until.isoformat()}",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "merges": [item.payload() for item in found],
        },
    )
