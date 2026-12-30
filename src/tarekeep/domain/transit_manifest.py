"""The page a carrier signs when the van leaves.

The road is the one place the depot cannot see its own stock. A manifest turns the
in-transit list into the sheet that travels with the load: every serial, the type, the
day it was handed over and the deposit it carries, with a line for the driver to sign
and a line for the customer to sign at the other end. It is written from the same
reading the report uses, so the page and the screen never disagree about what is out.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.in_transit import in_transit
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.money import format_cents


@dataclass(frozen=True)
class ManifestLine:
    """One serial on the carrier's load."""

    serial: str
    type_code: str
    since: date
    days: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "serial": self.serial,
            "type": self.type_code,
            "since": self.since.isoformat(),
            "days": self.days,
            "value_cents": self.value_cents,
        }


def transit_manifest(
    connection: sqlite3.Connection,
    *,
    carrier_code: str,
    carrier_name: str,
    on: date,
) -> tuple[str, tuple[ManifestLine, ...]]:
    """The manifest for one carrier's load on a day, and the serials it names."""
    found = [item for item in in_transit(connection, as_of=on) if item.carrier_code == carrier_code]
    lines = tuple(
        ManifestLine(
            serial=item.serial,
            type_code=item.type_code,
            since=item.since,
            days=item.days,
            value_cents=item.value_cents,
        )
        for item in found
    )
    body: list[str] = [
        paragraph(f"{carrier_name} ({carrier_code})"),
        paragraph(on.isoformat()),
        heading_line("Load in transit"),
        paragraph(
            "The serials below were handed to this carrier and have not been signed for at "
            "the other end. The driver counts them at the gate and the customer counts them "
            "at the door."
        ),
    ]
    body.extend(
        rows_table(
            ("SERIAL", "TYPE", "HANDED OVER", "DAYS", "DEPOSIT"),
            [
                (
                    line.serial,
                    line.type_code,
                    line.since.isoformat(),
                    str(line.days),
                    format_cents(line.value_cents),
                )
                for line in lines
            ],
        )
    )
    body.extend(
        detail_list(
            [
                ("Containers on the load", str(len(lines))),
                ("Deposit carried", format_cents(sum(line.value_cents for line in lines))),
                ("Oldest handover", "-" if not lines else lines[0].since.isoformat()),
            ]
        )
    )
    body.append(
        paragraph("Handed over by ______________________  Received by ______________________")
    )
    body.append(paragraph("Keep this page with the load."))
    title = f"Load in transit - {carrier_code}"
    return page(title=title, heading="Load in transit", lines=body), lines
