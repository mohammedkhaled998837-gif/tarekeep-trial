"""When each customer first took stock out."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.first_issues import first_issues
from tarekeep.money import format_cents


@reports.command("first-issues")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def first_issue_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Customers whose first issue fell in the period, the newest first."""
    since, until = report_period(context, since_text, until_text)
    found = first_issues(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.first_on.isoformat(),
            str(item.days_trading(until)),
            str(item.quantity_out),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "FIRST ISSUE", "DAYS", "OUT", "DEPOSIT"),
        csv_headers=("party", "name", "first_issue", "days", "quantity_out", "deposit"),
        empty="no customer took stock out for the first time in the period",
        closing=(
            f"{len(found)} customer(s) started trading over "
            f"{since.isoformat()}..{until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "parties": [item.payload(until) for item in found],
        },
    )
