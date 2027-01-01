"""Money the depot is sitting on for customers it no longer hears from."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.dormant_cash import NEVER_MOVED, dormant_cash
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("dormant-cash")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=180,
    show_default=True,
    help="Days with nothing recorded before the money counts as forgotten.",
)
@csv_option
@click.pass_obj
def dormant_cash_report(context: AppContext, over_days: int, out_path: str | None) -> None:
    """Customers holding deposit money with nothing recorded for a long time."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    found = dormant_cash(
        context.database.connection, today=context.clock.now().date(), over_days=over_days
    )
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.cash_cents),
            "-" if item.last_moved is None else item.last_moved.isoformat(),
            str(item.days_quiet) if item.days_quiet < NEVER_MOVED else "never",
            item.phone or item.email or "-",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "CASH", "LAST MOVED", "QUIET", "REACH"),
        csv_headers=("party", "name", "cash", "last_moved", "quiet", "reach"),
        closing=(
            f"{len(found)} customer(s) holding {format_cents(sum(i.cash_cents for i in found))} "
            f"with nothing recorded for {over_days} days"
            if found
            else f"nobody holding cash has been quiet for {over_days} days",
        ),
        payload={
            "parties": [item.payload() for item in found],
            "count": len(found),
            "cash_cents": sum(item.cash_cents for item in found),
        },
    )
