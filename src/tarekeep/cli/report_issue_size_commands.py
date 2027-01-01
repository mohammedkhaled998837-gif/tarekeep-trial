"""How big a handful each customer takes at a time."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.issue_size import issue_sizes


@reports.command("issue-size")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def issue_size_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Containers per issue per customer over the period, the biggest handful first."""
    since, until = report_period(context, since_text, until_text)
    found = issue_sizes(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.issues),
            str(item.quantity),
            f"{item.average:.1f}",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "ISSUES", "CONTAINERS", "PER ISSUE"),
        csv_headers=("party", "name", "issues", "quantity", "per_issue"),
        empty=f"nothing was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{sum(i.issues for i in found)} issue(s) of "
            f"{sum(i.quantity for i in found)} container(s) over "
            f"{since.isoformat()}..{until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "parties": [item.payload() for item in found],
        },
    )
