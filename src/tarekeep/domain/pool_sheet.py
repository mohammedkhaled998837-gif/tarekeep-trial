"""The sheet that goes on the wall beside the gate.

Everybody at the gate asks the same thing: how many of these are on site and how many are out.
This writes it large and plain, one line per type, with the number the ledger holds so the
answer does not depend on who is asked.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tarekeep.domain.letter_render import heading_line, page, paragraph, rows_table


@dataclass(frozen=True)
class PoolLine:
    """One type as it stands."""

    type_code: str
    type_name: str
    on_site: int
    out: int

    @property
    def total(self) -> int:
        """Everything of this type the pool still holds."""
        return self.on_site + self.out


def pool_sheet(connection: sqlite3.Connection) -> tuple[str, tuple[PoolLine, ...]]:
    """The wall sheet and the lines on it."""
    rows = connection.execute(
        """
        SELECT t.code, t.name,
               COALESCE((SELECT SUM(b.quantity) FROM pool_balances AS b
                         WHERE b.type_id = t.id AND b.party_id IS NULL), 0),
               COALESCE((SELECT SUM(h.quantity_outstanding) FROM deposit_holdings AS h
                         WHERE h.type_id = t.id), 0)
        FROM container_types AS t
        WHERE t.active = 1
        ORDER BY t.code
        """
    ).fetchall()
    lines = tuple(
        PoolLine(
            type_code=str(row[0]),
            type_name=str(row[1]),
            on_site=int(row[2]),
            out=int(row[3]),
        )
        for row in rows
    )
    body: list[str] = [
        heading_line("What the pool holds"),
        paragraph("On site is what is in the yard; out is what customers are holding."),
    ]
    body.extend(
        rows_table(
            ("TYPE", "NAME", "ON SITE", "OUT", "TOTAL"),
            [
                (line.type_code, line.type_name, str(line.on_site), str(line.out), str(line.total))
                for line in lines
            ],
        )
    )
    if not lines:
        body.append(paragraph("No container type is on the book."))
    return page(title="Pool sheet", heading="What the pool holds", lines=body), lines
