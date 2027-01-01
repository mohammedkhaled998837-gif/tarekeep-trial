"""How fast each customer pays once the statement is out."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.party_payment_speed import party_payment_speeds


@reports.command("party-payment-speed")
@period_options("First day a statement was issued.")
@csv_option
@click.pass_obj
def party_payment_speed_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements issued in the period, grouped by customer, the slowest average first."""
    since, until = report_period(context, since_text, until_text)
    found = party_payment_speeds(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.statements),
            str(item.paid),
            str(item.statements - item.paid),
            str(item.slowest_days),
            f"{item.average_days:.1f}",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "STATEMENTS", "PAID", "UNPAID", "SLOWEST", "AVERAGE"),
        csv_headers=(
            "party",
            "name",
            "statements",
            "paid",
            "unpaid",
            "slowest_days",
            "average_days",
        ),
        empty=f"no statement was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{len(found)} customer(s), {found[0].party_code} the slowest at "
            f"{found[0].average_days:.1f} day(s) on average",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "slowest_average": found[0].average_days if found else 0.0,
            "parties": [item.payload() for item in found],
        },
    )
