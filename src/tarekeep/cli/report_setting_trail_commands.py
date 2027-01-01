"""Every change to an operator setting."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.setting_trail import setting_trail


@reports.command("setting-trail")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def setting_trail_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Setting changes in the period, the newest first, with what each one was before."""
    since, until = report_period(context, since_text, until_text)
    found = setting_trail(context.database.connection, since=since, until=until)
    rows = [
        (
            item.key,
            item.on.isoformat(),
            item.was or "-",
            item.now or "-",
            item.actor_name,
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("SETTING", "DAY", "WAS", "NOW", "BY"),
        csv_headers=("setting", "day", "was", "now", "actor"),
        empty=f"no setting changed between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{len(found)} setting change(s) over {since.isoformat()}..{until.isoformat()}",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "changes": [item.payload() for item in found],
        },
    )
