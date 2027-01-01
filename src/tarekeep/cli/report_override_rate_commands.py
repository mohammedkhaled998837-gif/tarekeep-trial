"""How often a customer's deposit cap is let past."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.override_rate import override_rates


@reports.command("override-rate")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def override_rate_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Issues let past the cap against all issues, per customer, the highest rate first."""
    since, until = report_period(context, since_text, until_text)
    found = override_rates(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.issues),
            str(item.overrides),
            f"{item.percent:.1f}%",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "ISSUES", "OVERRIDES", "RATE"),
        csv_headers=("party", "name", "issues", "overrides", "percent"),
        empty=f"nothing was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{sum(i.overrides for i in found)} of {sum(i.issues for i in found)} issue(s) "
            "went past a cap",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "issues": sum(item.issues for item in found),
            "overrides": sum(item.overrides for item in found),
            "parties": [item.payload() for item in found],
        },
    )
