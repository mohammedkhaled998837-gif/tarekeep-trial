"""The note that asks a site to have its stock ready to count.

A count at a customer's yard that nobody warned them about counts whatever happens to be in the
front room. This writes the page that goes ahead of it: the day, the types the ledger expects and
how many of each, so the count is made against stock that was gathered for it rather than against
what the driver could reach.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.counts import find
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.errors import InputError


@dataclass(frozen=True)
class RequestLine:
    """One type the count expects to find at the site."""

    type_code: str
    expected: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {"type": self.type_code, "expected": self.expected}


def count_request(
    connection: sqlite3.Connection,
    *,
    session_id: str,
    party_code: str,
    party_name: str,
    on: date,
) -> tuple[str, tuple[RequestLine, ...]]:
    """The note for one site's count, and the lines it asks for."""
    session = find(connection, session_id)
    if session.location_party_id is None:
        raise InputError(
            f"count {session_id} is the depot's own, so there is no site to write to",
            code="count.no_site",
            session=session_id,
        )
    codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT id, code FROM container_types").fetchall()
    }
    lines = tuple(
        RequestLine(
            type_code=codes.get(line.type_id, line.type_id), expected=line.expected_quantity
        )
        for line in session.lines
    )
    total = sum(item.expected for item in lines)
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Stock count"),
        *detail_list(
            [
                ("Count", session.id),
                ("Day", on.isoformat()),
                ("Containers expected", str(total)),
            ]
        ),
        paragraph(
            "We are counting the stock held at your site. "
            "Please have everything of ours in one place that morning, empty as well as full."
        ),
    ]
    if lines:
        body.extend(
            rows_table(
                ("TYPE", "EXPECTED"),
                [(item.type_code, str(item.expected)) for item in lines],
            )
        )
    else:
        body.append(paragraph("The count has no lines on it yet."))
    return page(title=f"Stock count {party_code}", heading="Stock count", lines=body), lines
