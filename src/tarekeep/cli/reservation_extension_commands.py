"""Moving a promise's day when the customer calls to change it."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit
from tarekeep.cli.reservation_commands import reservation_group
from tarekeep.clock import parse_iso_date
from tarekeep.domain.reservation_extension import extend_reservation


@reservation_group.command("extend")
@click.argument("reference")
@click.option("--hold-until", "hold_until_text", required=True, help="The new last day.")
@click.option("--note", default=None, help="Why the day moved, for the record.")
@click.pass_obj
def extend(context: AppContext, reference: str, hold_until_text: str, note: str | None) -> None:
    """Push the day a promise stands, on a promise still open."""
    signer = context.signed_in()
    hold_until = parse_iso_date(hold_until_text, field="hold-until")
    with context.database.transaction() as connection:
        reservation = extend_reservation(
            connection,
            context.clock,
            actor=signer,
            reference=reference,
            hold_until=hold_until,
            note=note,
        )
    emit(
        Report(
            payload={"reservation": reservation.payload()},
            lines=(
                f"{reservation.id}  held until {reservation.expires_on.isoformat()}  "
                f"{reservation.quantity} promised",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
