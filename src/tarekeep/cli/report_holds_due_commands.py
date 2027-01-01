"""Promises whose hold runs out soon."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.holds_due import holds_due


@reports.command("holds-due")
@click.option(
    "--within-days",
    "within_days",
    type=int,
    default=7,
    show_default=True,
    help="How many days ahead to look for a hold running out.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to read from; today.")
@csv_option
@click.pass_obj
def holds_due_report(
    context: AppContext, within_days: int, as_of_text: str | None, out_path: str | None
) -> None:
    """Open promises whose hold lapses within the window, the soonest first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = holds_due(context.database.connection, on=on, within_days=within_days)
    rows = [
        (
            hold.party_code,
            hold.type_code,
            str(hold.quantity),
            hold.expires_on.isoformat(),
            str(hold.days_left(on)),
        )
        for hold in found
    ]
    lapsed = [hold for hold in found if hold.days_left(on) < 0]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "TYPE", "QTY", "HOLD UNTIL", "DAYS LEFT"),
        csv_headers=("party", "type", "quantity", "hold_until", "days_left"),
        empty=f"no hold lapses in the next {within_days} day(s) from {on.isoformat()}",
        closing=(
            f"{len(found)} hold(s) to watch, {sum(hold.quantity for hold in found)} "
            f"container(s), {len(lapsed)} already lapsed",
        ),
        payload={
            "as_of": on.isoformat(),
            "within_days": within_days,
            "count": len(found),
            "quantity": sum(hold.quantity for hold in found),
            "holds": [hold.payload(on) for hold in found],
        },
    )
