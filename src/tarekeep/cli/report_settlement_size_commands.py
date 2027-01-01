"""How large a payment each customer makes."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.settlement_size import settlement_sizes
from tarekeep.money import format_cents


@reports.command("settlement-size")
@csv_option
@click.pass_obj
def settlement_size_report(context: AppContext, out_path: str | None) -> None:
    """Each customer's receipts with the smallest, largest and average, biggest average first."""
    found = settlement_sizes(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.receipts),
            format_cents(item.smallest_cents),
            format_cents(item.largest_cents),
            format_cents(item.average_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "RECEIPTS", "SMALLEST", "LARGEST", "AVERAGE"),
        csv_headers=("party", "name", "receipts", "smallest", "largest", "average"),
        empty="no deposit money has moved",
        closing=(
            f"{sum(i.receipts for i in found)} receipt(s) from {len(found)} customer(s), "
            f"{format_cents(sum(i.total_cents for i in found))} in total",
        ),
        payload={
            "count": len(found),
            "total_cents": sum(item.total_cents for item in found),
            "parties": [item.payload() for item in found],
        },
    )
