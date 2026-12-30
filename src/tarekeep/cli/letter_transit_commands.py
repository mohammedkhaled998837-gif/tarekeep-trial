"""The manifest a carrier signs when the van leaves."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.letter_group import letters
from tarekeep.cli.letter_page import write_page
from tarekeep.cli.output import Report, emit
from tarekeep.domain.parties import require_party
from tarekeep.domain.transit_manifest import transit_manifest
from tarekeep.errors import RuleViolation
from tarekeep.money import format_cents
from tarekeep.spec.enums import PartyRole


@letters.command("transit-manifest")
@click.option("--carrier", "carrier_reference", required=True, help="Carrier the load is with.")
@click.option("--on", "on_text", default=None, help="Day on the page; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def transit_manifest_page(
    context: AppContext, carrier_reference: str, on_text: str | None, out_path: str
) -> None:
    """Write the page the driver and the customer both sign for a carrier's load."""
    connection = context.database.connection
    carrier = require_party(connection, carrier_reference)
    if carrier.role is not PartyRole.CARRIER:
        raise RuleViolation(
            f"{carrier.code} is a {carrier.role.value}, so it does not carry a load",
            code="letter.not_a_carrier",
            party=carrier.code,
            role=carrier.role.value,
        )
    on = day_or_today(context, on_text, field="on")
    body, lines = transit_manifest(
        connection,
        carrier_code=carrier.code,
        carrier_name=carrier.name,
        on=on,
    )
    target = write_page(out_path, body)
    value = sum(line.value_cents for line in lines)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "carrier": carrier.code,
                "containers": len(lines),
                "value_cents": value,
                "lines": [line.payload() for line in lines],
            },
            lines=(
                f"wrote {target}",
                f"{carrier.code}: {len(lines)} container(s), {format_cents(value)} carried",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
