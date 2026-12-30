"""The covering note that goes out with a run of statements.

A statement run is handed over as a pile, and the pile needs a top sheet: how many statements,
which periods they cover, what they close at in total, and who is signing the run. Without it
the customer's copy and the depot's copy are only matched by counting.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.money import format_cents


@dataclass(frozen=True)
class CoverLine:
    """One statement in the run."""

    party_code: str
    party_name: str
    statement_id: str
    closing_cents: int


def statement_cover(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[str, tuple[CoverLine, ...]]:
    """The covering note for the statements whose period ends in the stretch."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, s.id, s.closing_value_cents
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.superseded_by IS NULL
          AND s.period_end >= :since AND s.period_end <= :until
        ORDER BY p.code
        """,
        {"since": since.isoformat(), "until": until.isoformat()},
    ).fetchall()
    lines = tuple(
        CoverLine(
            party_code=str(row[0]),
            party_name=str(row[1]),
            statement_id=str(row[2]),
            closing_cents=int(row[3]),
        )
        for row in rows
    )
    total = sum(line.closing_cents for line in lines)
    body: list[str] = [
        paragraph(f"Statements for the period ending {until.isoformat()}"),
        heading_line("Statement run"),
        paragraph("The statements below are in this pile. Sign for the run, not for each page."),
    ]
    body.extend(
        rows_table(
            ("CUSTOMER", "STATEMENT", "CLOSING"),
            [
                (
                    f"{line.party_code} {line.party_name}",
                    line.statement_id,
                    format_cents(line.closing_cents),
                )
                for line in lines
            ],
        )
    )
    body.extend(
        detail_list(
            [
                ("Statements in the run", str(len(lines))),
                ("Closing in total", format_cents(total)),
            ]
        )
    )
    if not lines:
        body.append(paragraph("No statement covers a period ending in this stretch."))
    body.append(paragraph("Run signed by ______________________  Date ____________"))
    title = f"Statement run - {until.isoformat()}"
    return page(title=title, heading="Statement run", lines=body), lines
