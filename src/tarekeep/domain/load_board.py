"""The board the yard works from on the morning of the pickups.

A driver with ten promises on the day needs one sheet: which customer, which type and how many.
Reading it off ten reservation rows is how a van leaves short, so this builds the board for a day,
grouped by customer and totalled by type.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)

OPEN = "open"


@dataclass(frozen=True)
class BoardLine:
    """One customer's promises for the day."""

    party_code: str
    party_name: str
    containers: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "containers": self.containers,
        }


@dataclass(frozen=True)
class BoardType:
    """How many of one type the day asks for."""

    type_code: str
    quantity: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {"type": self.type_code, "quantity": self.quantity}


def load_board(
    connection: sqlite3.Connection, *, on: date
) -> tuple[str, tuple[BoardLine, ...], tuple[BoardType, ...]]:
    """The board for one day, the customers on it, and what it asks for by type."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, t.code, r.quantity
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        JOIN container_types AS t ON t.id = r.type_id
        WHERE r.status = :open AND r.pickup_on = :on
        ORDER BY p.code, t.code
        """,
        {"open": OPEN, "on": to_iso_date(on)},
    ).fetchall()
    per_party: dict[tuple[str, str], int] = {}
    per_type: dict[str, int] = {}
    for party_code, party_name, type_code, quantity in rows:
        key = (str(party_code), str(party_name))
        per_party[key] = per_party.get(key, 0) + int(quantity)
        per_type[str(type_code)] = per_type.get(str(type_code), 0) + int(quantity)
    lines = tuple(
        BoardLine(party_code=code, party_name=name, containers=quantity)
        for (code, name), quantity in per_party.items()
    )
    types = tuple(
        BoardType(type_code=code, quantity=quantity) for code, quantity in sorted(per_type.items())
    )
    total = sum(item.quantity for item in types)
    body: list[str] = [
        heading_line("Loading board"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Customers", str(len(lines))),
                ("Containers", str(total)),
                ("Types", str(len(types))),
            ]
        ),
        paragraph(
            "Everything below is promised for collection today. "
            "Load it before the first van leaves the yard."
        ),
    ]
    if lines:
        body.extend(
            rows_table(
                ("PARTY", "NAME", "CONTAINERS"),
                [(item.party_code, item.party_name, str(item.containers)) for item in lines],
            )
        )
        body.extend(
            rows_table(
                ("TYPE", "CONTAINERS"),
                [(item.type_code, str(item.quantity)) for item in types],
            )
        )
    else:
        body.append(paragraph("Nothing is promised for collection today."))
    return page(title="Loading board", heading="Loading board", lines=body), lines, types
