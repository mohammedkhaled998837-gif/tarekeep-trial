"""The note a driver takes to the door.

The customer signs for what the van carries, and the yard needs the note to match what the
ledger says is out. This writes the page: each type with the quantity still out and what it
carries in deposit, plus the customer's own details, so a wrong count is caught at the gate.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.money import format_cents


@dataclass(frozen=True)
class NoteLine:
    """One type the customer currently holds."""

    type_code: str
    quantity: int
    rate_cents: int

    @property
    def value_cents(self) -> int:
        """What the quantity carries at the rate it was charged."""
        return self.rate_cents * self.quantity


def delivery_note(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    phone: str | None,
    on: date,
) -> tuple[str, tuple[NoteLine, ...]]:
    """The note for one customer, and the lines it lists on the note's day.

    The note goes out with a van on a day, so it names what the customer will be holding on
    that day: a note dated for a run that has already happened would otherwise show the stock
    the customer has taken since, and the driver would count the wrong crates.
    """
    type_codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT t.id, t.code FROM container_types AS t").fetchall()
    }
    held: dict[str, list[int]] = {}
    for holding in outstanding_as_of(connection, on=on):
        if holding.party_id != party_id:
            continue
        bucket = held.setdefault(type_codes[holding.type_id], [0, 0])
        bucket[0] += holding.quantity_outstanding
        bucket[1] = max(bucket[1], holding.rate_cents)
    lines = tuple(
        NoteLine(type_code=code, quantity=bucket[0], rate_cents=bucket[1])
        for code, bucket in sorted(held.items())
    )
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        paragraph(f"{on.isoformat()}"),
        heading_line("What the van is carrying"),
        paragraph(
            "Count the containers at the door against this note. Any difference goes on the "
            "note before it is signed."
        ),
    ]
    body.extend(
        rows_table(
            ("TYPE", "QUANTITY", "DEPOSIT EACH", "VALUE"),
            [
                (
                    line.type_code,
                    str(line.quantity),
                    format_cents(line.rate_cents),
                    format_cents(line.value_cents),
                )
                for line in lines
            ],
        )
    )
    body.extend(
        detail_list(
            [
                ("Containers", str(sum(line.quantity for line in lines))),
                ("Deposit carried", format_cents(sum(line.value_cents for line in lines))),
                ("Phone on file", phone or "-"),
            ]
        )
    )
    if not lines:
        body.append(paragraph("Nothing is out with this customer."))
    body.append(paragraph("Received by ______________________  Date ____________"))
    title = f"Delivery note - {party_code}"
    return page(title=title, heading="Delivery note", lines=body), lines
