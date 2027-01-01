"""Customers holding stock at a price nobody agreed with them."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.rate_missing import missing_rates
from tarekeep.money import format_cents


@reports.command("rate-missing")
@click.option("--as-of", "as_of_text", default=None, help="The day to read rates on; today.")
@csv_option
@click.pass_obj
def rate_missing_report(context: AppContext, as_of_text: str | None, out_path: str | None) -> None:
    """Holdings with no agreed rate on the book, the biggest holding first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = missing_rates(context.database.connection, on=on)
    rows = [
        (
            item.party_code,
            item.type_code,
            str(item.quantity),
            format_cents(item.list_cents),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "TYPE", "OUT", "LIST RATE", "VALUE"),
        csv_headers=("party", "type", "quantity", "list_rate", "value"),
        empty=f"every holding had an agreed rate on {on.isoformat()}",
        closing=(
            f"{len(found)} holding(s) at the list price, "
            f"{format_cents(sum(item.value_cents for item in found))} on {on.isoformat()}",
        ),
        payload={
            "as_of": on.isoformat(),
            "count": len(found),
            "value_cents": sum(item.value_cents for item in found),
            "holdings": [item.payload() for item in found],
        },
    )
