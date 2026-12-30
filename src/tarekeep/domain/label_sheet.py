"""The labels that go on the containers themselves.

A pooled crate needs nothing written on it; a serial-tracked one needs its number on a label
before it can be found again. This writes a sheet of labels for the serials a depot registered,
one block each, so the yard can print and stick rather than write by hand.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.letter_render import heading_line, page, paragraph, rows_table


@dataclass(frozen=True)
class Label:
    """One serial waiting for a label."""

    serial: str
    type_code: str
    acquired_on: date


def label_sheet(
    connection: sqlite3.Connection, *, type_code: str, since: date, until: date
) -> tuple[str, tuple[Label, ...]]:
    """The sheet for one type's serials registered in the period, and the labels on it."""
    rows = connection.execute(
        """
        SELECT c.serial, t.code, c.acquired_on
        FROM containers AS c
        JOIN container_types AS t ON t.id = c.type_id
        WHERE t.code = :code
          AND c.acquired_on >= :since AND c.acquired_on <= :until
        ORDER BY c.serial
        """,
        {"code": type_code, "since": since.isoformat(), "until": until.isoformat()},
    ).fetchall()
    labels = tuple(
        Label(
            serial=str(row[0]),
            type_code=str(row[1]),
            acquired_on=date.fromisoformat(str(row[2])),
        )
        for row in rows
    )
    body: list[str] = [
        paragraph(f"{type_code} - {since.isoformat()} to {until.isoformat()}"),
        heading_line("Container labels"),
        paragraph("Cut along the lines and stick one label on each container."),
    ]
    body.extend(
        rows_table(
            ("SERIAL", "TYPE", "ACQUIRED"),
            [(label.serial, label.type_code, label.acquired_on.isoformat()) for label in labels],
        )
    )
    if not labels:
        body.append(paragraph("No serial of this type was registered in the period."))
    title = f"Labels - {type_code}"
    return page(title=title, heading="Container labels", lines=body), labels
