"""The promise side of the reports: what customers said they would collect and did not."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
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
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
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
    lines = list(
        table(("RESERVATION", "PARTY", "TYPE", "QTY", "PICKUP", "DAYS LATE", "NOTE"), rows)
    )
    lines.append("")
    if found:
        promised = sum(item.quantity for item in found)
        lines.append(f"{len(found)} promise(s) missed, {promised} container(s) still held")
    else:
        lines.append("every promise that has come due was collected")
    payload: dict[str, object] = {
        "missed": [item.payload() for item in found],
        "count": len(found),
        "quantity": sum(item.quantity for item in found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("reservation", "party", "type", "quantity", "pickup_on", "days_late", "note"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
