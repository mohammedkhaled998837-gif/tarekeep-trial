"""How long a customer went before paying anything at all."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.first_payment import first_payments


@reports.command("first-payment")
@csv_option
@click.pass_obj
def first_payment_report(context: AppContext, out_path: str | None) -> None:
    """Customers that took stock before they ever paid, the longest wait first."""
    found = first_payments(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.first_issue_on.isoformat(),
            "-" if item.first_paid_on is None else item.first_paid_on.isoformat(),
            "-" if item.days is None else str(item.days),
        )
        for item in found
    ]
    never = [item for item in found if item.days is None]
    paid = [item for item in found if item.days is not None]
    lines = []
    if never:
        lines.append(f"{len(never)} customer(s) have never paid anything")
    if paid:
        average = sum(item.days or 0 for item in paid) // len(paid)
        lines.append(f"{len(paid)} customer(s) paid, {average} day(s) on average")
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "FIRST ISSUE", "FIRST PAID", "DAYS"),
        csv_headers=("party", "name", "first_issue", "first_paid", "days"),
        empty="no customer has been issued stock yet",
        closing=lines,
        payload={
            "never_paid": len(never),
            "rows": [item.payload() for item in found],
        },
    )
