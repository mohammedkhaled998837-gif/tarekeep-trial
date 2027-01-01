"""What each customer has paid in and taken back out."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.deposit_balance import deposit_balances
from tarekeep.money import format_cents


@reports.command("deposit-balance")
@csv_option
@click.pass_obj
def deposit_balance_report(context: AppContext, out_path: str | None) -> None:
    """Collected against refunded per customer over the whole book, the largest held first."""
    found = deposit_balances(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.collected_cents),
            format_cents(item.refunded_cents),
            format_cents(item.forfeited_cents),
            format_cents(item.held_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "COLLECTED", "REFUNDED", "FORFEITED", "HELD"),
        csv_headers=("party", "name", "collected", "refunded", "forfeited", "held"),
        empty="no deposit money has moved",
        closing=(
            f"{format_cents(sum(i.held_cents for i in found))} held across "
            f"{len(found)} customer(s)",
        ),
        payload={
            "count": len(found),
            "held_cents": sum(item.held_cents for item in found),
            "parties": [item.payload() for item in found],
        },
    )
