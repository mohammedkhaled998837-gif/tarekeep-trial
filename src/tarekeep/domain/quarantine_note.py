"""The note that goes with a customer's containers that are out of service.

A container goes to quarantine on the day it is found damaged, and the customer hears about it
when the deposit on it is questioned, months later. This writes the page that closes that gap: the
serials, the type, the day each one came out of service and how long it has been waiting, so the
note that travels with the stock says what the depot is holding and since when.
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
from tarekeep.domain.quarantine import waiting


@dataclass(frozen=True)
class QuarantineLine:
    """One of the customer's containers sitting out of service."""

    serial: str
    type_code: str
    since: date
    days_waiting: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "serial": self.serial,
            "type": self.type_code,
            "since": self.since.isoformat(),
            "days_waiting": self.days_waiting,
        }


def quarantine_note(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    on: date,
) -> tuple[str, tuple[QuarantineLine, ...]]:
    """The note for one customer, and the containers it names."""
    held = {
        str(row[0])
        for row in connection.execute(
            "SELECT id FROM containers WHERE holder_party_id = :party", {"party": party_id}
        ).fetchall()
    }
    held |= {
        str(row[0])
        for row in connection.execute(
            """
            SELECT DISTINCT mc.container_id
            FROM movements AS m
            JOIN movement_containers AS mc ON mc.movement_id = m.id
            WHERE m.kind = 'damage' AND m.from_party_id = :party AND m.occurred_on <= :on
            """,
            {"party": party_id, "on": on.isoformat()},
        ).fetchall()
    }
    lines = tuple(
        QuarantineLine(
            serial=item.serial,
            type_code=item.type_code,
            since=item.since,
            days_waiting=item.days_waiting,
        )
        for item in waiting(connection, as_of=on)
        if item.container_id in held
    )
    oldest = lines[0] if lines else None
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Containers out of service"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Containers", str(len(lines))),
                ("Oldest", f"since {oldest.since.isoformat()}" if oldest else "none"),
            ]
        ),
        paragraph(
            "These came back damaged and are with us for inspection. "
            "The deposit on them stays on your account until we have looked at each one."
        ),
    ]
    if lines:
        body.extend(
            rows_table(
                ("SERIAL", "TYPE", "SINCE", "DAYS"),
                [
                    (item.serial, item.type_code, item.since.isoformat(), str(item.days_waiting))
                    for item in lines
                ],
            )
        )
    else:
        body.append(paragraph("Nothing of yours is out of service today."))
    return page(title=f"Out of service {party_code}", heading="Out of service", lines=body), lines
