"""How much of the book each customer is."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.party_share import party_shares
from tarekeep.money import format_cents

TOP_SHARE = 4


@reports.command("party-share")
@csv_option
@click.pass_obj
def party_share_report(context: AppContext, out_path: str | None) -> None:
    """Each customer's share of the deposit book, the biggest first."""
    shares, total = party_shares(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.quantity),
            format_cents(item.value_cents),
            f"{item.share(total):.1f}%",
        )
        for item in shares
    ]
    biggest = shares[:TOP_SHARE]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "OUT", "VALUE", "SHARE"),
        csv_headers=("party", "name", "quantity", "value", "share"),
        empty="no customer is holding stock",
        closing=(
            f"{len(shares)} customer(s) carry {format_cents(total)}; the top {len(biggest)} "
            f"carry {sum(item.share(total) for item in biggest):.1f}%",
        ),
        payload={
            "total_cents": total,
            "top_share": round(sum(item.share(total) for item in shares[:TOP_SHARE]), 1),
            "parties": [item.payload(total) for item in shares],
        },
    )
