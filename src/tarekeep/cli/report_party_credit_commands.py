"""Customers whose cash on the books is worth more than the stock they hold."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.party_credit import party_credits
from tarekeep.money import format_cents


@reports.command("party-credit")
@click.option("--on", "on_text", default=None, help="Day to read the book on; today by default.")
@csv_option
@click.pass_obj
def party_credit_report(context: AppContext, on_text: str | None, out_path: str | None) -> None:
    """Customers holding more cash with the depot than their stock carries, the largest first."""
    on = day_or_today(context, on_text, field="on")
    found = party_credits(context.database.connection, on=on)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.cash_cents),
            format_cents(item.owed_cents),
            format_cents(item.excess_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "CASH", "STOCK", "IN CREDIT"),
        csv_headers=("party", "name", "cash", "owed", "excess"),
        empty=f"no customer is in credit on {on.isoformat()}",
        closing=(
            f"{len(found)} customer(s) in credit, "
            f"{format_cents(sum(item.excess_cents for item in found))} held beyond the stock",
        ),
        payload={
            "on": on.isoformat(),
            "count": len(found),
            "excess_cents": sum(item.excess_cents for item in found),
            "parties": [item.payload() for item in found],
        },
    )
