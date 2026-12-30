"""The work list for stock that has been out too long.

The late-return report is read on a screen; the yard needs it on paper with a column for the
phone call. This writes that list: the customer, the type, how long it has been out, and a blank
space for what was said.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.domain.letter_render import heading_line, page, paragraph, rows_table


@dataclass(frozen=True)
class OverdueLine:
    """One lot that has been out past the window."""

    party_code: str
    party_name: str
    type_code: str
    quantity: int
    issued_on: date

    def days_out(self, on: date) -> int:
        """How long the lot has been out."""
        return (on - self.issued_on).days


def overdue_sheet(
    connection: sqlite3.Connection, *, on: date, over_days: int
) -> tuple[str, tuple[OverdueLine, ...]]:
    """The work list and the lots on it, as they stood on the sheet's day.

    A lot given back after the day the sheet is dated for was still out then, and the clerk
    holding the sheet would ring a customer who had already settled. The quantity chased is
    the quantity that was out on the day, not the quantity the ledger records now.
    """
    cutoff = date.fromordinal(on.toordinal() - over_days)
    parties = {
        str(row[0]): (str(row[1]), str(row[2]))
        for row in connection.execute("SELECT p.id, p.code, p.name FROM parties AS p").fetchall()
    }
    type_codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT t.id, t.code FROM container_types AS t").fetchall()
    }
    lines = tuple(
        OverdueLine(
            party_code=parties[holding.party_id][0],
            party_name=parties[holding.party_id][1],
            type_code=type_codes[holding.type_id],
            quantity=holding.quantity_outstanding,
            issued_on=holding.issued_on,
        )
        for holding in outstanding_as_of(connection, on=on)
        if holding.issued_on <= cutoff
    )
    body: list[str] = [
        paragraph(f"{on.isoformat()} - out more than {over_days} day(s)"),
        heading_line("Stock to chase"),
        paragraph("Ring each customer and write what they said in the last column."),
    ]
    body.extend(
        rows_table(
            ("CUSTOMER", "TYPE", "QTY", "OUT DAYS", "WHAT THEY SAID"),
            [
                (
                    f"{line.party_code} {line.party_name}",
                    line.type_code,
                    str(line.quantity),
                    str(line.days_out(on)),
                    "",
                )
                for line in lines
            ],
        )
    )
    if not lines:
        body.append(paragraph("Nothing has been out that long."))
    return page(title="Stock to chase", heading="Stock to chase", lines=body), lines
