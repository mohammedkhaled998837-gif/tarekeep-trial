"""The promise side of the reports: what customers said they would collect and did not."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.reservation_queue import missed_pickups
from tarekeep.errors import InputError


@reports.command("no-shows")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=0,
    show_default=True,
    help="Only promises at least this many days late.",
)
@csv_option
@click.pass_obj
def no_shows(context: AppContext, over_days: int, out_path: str | None) -> None:
    """Reservations whose pickup day has gone by and nobody came."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    connection = context.database.connection
    found = missed_pickups(connection, today=context.clock.now().date(), min_days=over_days)
    rows = [
        (
            item.reservation_id,
            item.party_code,
            item.type_code,
            str(item.quantity),
            item.pickup_on.isoformat(),
            str(item.days_late),
            item.note or "",
        )
        for item in found
    ]
    promised = sum(item.quantity for item in found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("RESERVATION", "PARTY", "TYPE", "QTY", "PICKUP", "DAYS LATE", "NOTE"),
        csv_headers=("reservation", "party", "type", "quantity", "pickup_on", "days_late", "note"),
        closing=(
            f"{len(found)} promise(s) missed, {promised} container(s) still held"
            if found
            else "every promise that has come due was collected",
        ),
        payload={
            "missed": [item.payload() for item in found],
            "count": len(found),
            "quantity": promised,
        },
    )
