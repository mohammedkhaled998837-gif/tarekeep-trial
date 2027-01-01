"""How much the book changed each day."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.audit_load import audit_load


@reports.command("audit-load")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def audit_load_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Recorded changes day by day over the period, the busiest day first."""
    since, until = report_period(context, since_text, until_text)
    found = audit_load(context.database.connection, since=since, until=until)
    rows = [
        (item.on.isoformat(), str(item.changes), str(item.actors), str(item.kinds))
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("DAY", "CHANGES", "ACTORS", "KINDS"),
        csv_headers=("day", "changes", "actors", "kinds"),
        empty=f"nothing was recorded between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{sum(item.changes for item in found)} change(s) on "
            f"{len(found)} day(s), busiest {found[0].on.isoformat()}",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "changes": sum(item.changes for item in found),
            "days": len(found),
            "days_detail": [item.payload() for item in found],
        },
    )
