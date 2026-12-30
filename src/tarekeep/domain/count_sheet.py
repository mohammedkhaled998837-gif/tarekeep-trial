"""The sheet the yard takes to the shelves.

A count is only as good as the paper it was written on: the sheet has to say what the ledger
expects, leave a line to write what was found, and carry the day and the site so two counts of
the same type are never mixed up. This writes that page.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.letter_render import (
    heading_line,
    page,
    paragraph,
    rows_table,
)


@dataclass(frozen=True)
class SheetLine:
    """One type to count, with what the ledger expects to find."""

    type_code: str
    type_name: str
    expected: int


def count_sheet(
    connection: sqlite3.Connection, *, on: date, where: str, party_id: str | None
) -> tuple[str, tuple[SheetLine, ...]]:
    """The sheet for one site, and the lines it asks to be counted."""
    rows = connection.execute(
        """
        SELECT t.code, t.name,
               COALESCE((SELECT SUM(b.quantity) FROM pool_balances AS b
                         WHERE b.type_id = t.id
                           AND (b.party_id IS :party OR (:party IS NULL AND b.party_id IS NULL))),
                        0)
        FROM container_types AS t
        WHERE t.active = 1 AND t.tracking = 'pooled'
        ORDER BY t.code
        """,
        {"party": party_id},
    ).fetchall()
    lines = tuple(
        SheetLine(type_code=str(row[0]), type_name=str(row[1]), expected=int(row[2]))
        for row in rows
    )
    body: list[str] = [
        paragraph(f"{where} - {on.isoformat()}"),
        heading_line("Stock count sheet"),
        paragraph("Write what you actually found in the last column. Do not change the expected."),
    ]
    body.extend(
        rows_table(
            ("TYPE", "NAME", "EXPECTED", "COUNTED"),
            [(line.type_code, line.type_name, str(line.expected), "") for line in lines],
        )
    )
    body.append(paragraph("Counted by ______________________  Checked by ______________________"))
    if not lines:
        body.append(paragraph("No pooled type is on the book."))
    title = f"Count sheet - {where}"
    return page(title=title, heading="Stock count sheet", lines=body), lines
