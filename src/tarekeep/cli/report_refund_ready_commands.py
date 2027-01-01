"""Customers whose stock is all back and whose money is still held."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.refund_ready import refund_ready
from tarekeep.money import format_cents


@reports.command("refund-ready")
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@csv_option
@click.pass_obj
def refund_ready_report(context: AppContext, as_of_text: str | None, out_path: str | None) -> None:
    """Customers owed money with nothing of theirs out, the largest balance first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = refund_ready(context.database.connection, on=on)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.held_cents),
            "-" if item.last_moved_on is None else item.last_moved_on.isoformat(),
            "-" if item.days_waiting(on) is None else str(item.days_waiting(on)),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "HELD", "LAST MOVED", "DAYS"),
        csv_headers=("party", "name", "held", "last_moved", "days"),
        empty=f"nobody is owed money with nothing out on {on.isoformat()}",
        closing=(
            f"{len(found)} customer(s) owed {format_cents(sum(i.held_cents for i in found))}",
        ),
        payload={
            "as_of": on.isoformat(),
            "count": len(found),
            "held_cents": sum(item.held_cents for item in found),
            "parties": [item.payload(on) for item in found],
        },
    )
