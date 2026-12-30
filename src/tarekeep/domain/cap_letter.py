"""The letter a depot sends a customer who has used up their deposit cap.

A cap only works if the customer hears about it before the next order is turned away. This
writes the page: what they hold, what that is worth, where the cap sits, and how much room is
left, so the conversation at the counter starts from the same numbers on both sides.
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
class CapLine:
    """One type the customer holds against the cap."""

    type_code: str
    quantity: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
        }


def cap_letter(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    on: date,
    limit_cents: int,
) -> tuple[str, tuple[CapLine, ...]]:
    """The letter for one customer, and the stock it counts against the cap on its day.

    A letter dated for a day is about what the customer held then: counting today's stock
    would tell a customer who had already given crates back that they are still against the
    cap, and one who has taken more since that they have room they never had.
    """
    type_codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT t.id, t.code FROM container_types AS t").fetchall()
    }
    held_by_type: dict[str, list[int]] = {}
    for holding in outstanding_as_of(connection, on=on):
        if holding.party_id != party_id:
            continue
        bucket = held_by_type.setdefault(type_codes[holding.type_id], [0, 0])
        bucket[0] += holding.quantity_outstanding
        bucket[1] += holding.quantity_outstanding * holding.rate_cents
    lines = tuple(
        CapLine(type_code=code, quantity=bucket[0], value_cents=bucket[1])
        for code, bucket in sorted(held_by_type.items())
    )
    held = sum(item.value_cents for item in lines)
    room = limit_cents - held
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Your deposit cap"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Deposit held", format_cents(held)),
                ("Your cap", format_cents(limit_cents)),
                ("Room left", format_cents(room) if room > 0 else "none"),
            ]
        ),
        paragraph(
            "This is the stock we hold your deposit against today. "
            "Once the deposit reaches the cap we cannot send more until some of it comes back."
        ),
    ]
    if lines:
        body.extend(
            rows_table(
                ("TYPE", "QUANTITY", "DEPOSIT"),
                [
                    (item.type_code, str(item.quantity), format_cents(item.value_cents))
                    for item in lines
                ],
            )
        )
    else:
        body.append(paragraph("Nothing of ours is out with you today."))
    return page(title=f"Deposit cap {party_code}", heading="Deposit cap", lines=body), lines
