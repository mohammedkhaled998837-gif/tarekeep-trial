"""How often each customer comes to the yard."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.issue_frequency import issue_frequency


@reports.command("issue-frequency")
@period_options("First day of the stretch.")
@csv_option
@click.pass_obj
def issue_frequency_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Issues per customer per month over the stretch, the busiest first."""
    since, until = report_period(context, since_text, until_text)
    found = issue_frequency(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.issues),
            str(item.months),
            f"{item.per_month:.2f}",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "ISSUES", "MONTHS", "PER MONTH"),
        csv_headers=("party", "name", "issues", "months", "per_month"),
        empty=f"nothing was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{sum(i.issues for i in found)} issue(s) from {len(found)} customer(s) over "
            f"{found[0].months} month(s)",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "months": found[0].months if found else 0,
            "parties": [item.payload() for item in found],
        },
    )
