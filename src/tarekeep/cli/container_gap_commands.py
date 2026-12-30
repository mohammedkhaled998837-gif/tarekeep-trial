"""Finding the numbers a delivery should have brought and did not."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.container_commands import containers
from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit, table
from tarekeep.domain.container_gaps import serial_gaps


@containers.command("gaps")
@click.argument("prefix")
@click.option("--from", "from_text", required=True, type=int, help="First number expected.")
@click.option("--to", "to_text", required=True, type=int, help="Last number expected.")
@click.option("--width", type=int, default=None, help="Zero-pad the number to this many digits.")
@click.pass_obj
def gaps(context: AppContext, prefix: str, from_text: int, to_text: int, width: int | None) -> None:
    """Which numbers in a range the pool never received."""
    reading = serial_gaps(
        context.database.connection,
        prefix=prefix,
        start=from_text,
        end=to_text,
        width=width,
    )
    rows = [(serial, "missing") for serial in reading.missing]
    lines = list(table(("SERIAL", "STATE"), rows))
    lines.append("")
    lines.append(
        f"{len(reading.missing)} of {reading.expected} number(s) between "
        f"{reading.first} and {reading.last} are not in the pool"
    )
    emit(
        Report(payload=reading.payload(), lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
