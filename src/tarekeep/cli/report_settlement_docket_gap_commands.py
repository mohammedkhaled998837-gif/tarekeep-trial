"""Money that moved with no docket to match it against."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.settlement_docket_gap import settlement_docket_gaps
from tarekeep.money import format_cents


@reports.command("settlement-docket-gap")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def settlement_docket_gap_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Receipts in the period with no docket written down, the most money first."""
    since, until = report_period(context, since_text, until_text)
    found = settlement_docket_gaps(context.database.connection, since=since, until=until)
    rows = [
        (item.party_code, item.party_name, str(item.receipts), format_cents(item.cents))
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "RECEIPTS", "MONEY"),
        csv_headers=("party", "name", "receipts", "cents"),
        empty=(f"every receipt between {since.isoformat()} and {until.isoformat()} has a docket"),
        closing=(
            f"{sum(item.receipts for item in found)} receipt(s) with no docket, "
            f"{format_cents(sum(item.cents for item in found))} to match",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "receipts": sum(item.receipts for item in found),
            "cents": sum(item.cents for item in found),
            "parties": [item.payload() for item in found],
        },
    )
