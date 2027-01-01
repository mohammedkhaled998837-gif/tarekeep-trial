"""What kinds of change a period was made of."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.audit_kind_mix import audit_kind_mix


@reports.command("audit-kinds")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def audit_kind_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """The period's recorded changes by kind, the most frequent first."""
    since, until = report_period(context, since_text, until_text)
    found = audit_kind_mix(context.database.connection, since=since, until=until)
    rows = [(item.action, str(item.changes), str(item.actors)) for item in found]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("ACTION", "CHANGES", "ACTORS"),
        csv_headers=("action", "changes", "actors"),
        empty=f"nothing was recorded between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} kind(s) of change, {sum(item.changes for item in found)} in total",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "kinds": [item.payload() for item in found],
        },
    )
