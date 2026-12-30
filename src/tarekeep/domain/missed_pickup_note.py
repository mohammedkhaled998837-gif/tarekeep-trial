"""The note that chases a promise the customer did not come to collect.

A reservation holds stock for a day, and when that day goes by the stock sits on the floor waiting
for a phone call nobody makes. This writes the note instead: what was held, the day it was held
for, how late it is and the day the hold lapses, so the customer either comes or the stock is
released with both sides knowing why.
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
from tarekeep.domain.reservation_queue import missed_pickups
from tarekeep.errors import InputError


@dataclass(frozen=True)
class LatePromise:
    """One reservation of the customer's that is past its pickup day."""

    reservation_id: str
    type_code: str
    quantity: int
    pickup_on: date
    expires_on: date
    days_late: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "reservation": self.reservation_id,
            "type": self.type_code,
            "quantity": self.quantity,
            "pickup_on": self.pickup_on.isoformat(),
            "expires_on": self.expires_on.isoformat(),
            "days_late": self.days_late,
        }


def missed_pickup_note(
    connection: sqlite3.Connection,
    *,
    party_code: str,
    party_name: str,
    on: date,
) -> tuple[str, tuple[LatePromise, ...]]:
    """The note for one customer's late promises, and the promises it names."""
    lines = tuple(
        LatePromise(
            reservation_id=item.reservation_id,
            type_code=item.type_code,
            quantity=item.quantity,
            pickup_on=item.pickup_on,
            expires_on=item.expires_on,
            days_late=item.days_late,
        )
        for item in missed_pickups(connection, today=on)
        if item.party_code == party_code
    )
    if not lines:
        raise InputError(
            f"{party_code} has no promise past its pickup day",
            code="reservation.none_late",
            party=party_code,
        )
    oldest = lines[0]
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Stock we are still holding for you"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Promises", str(len(lines))),
                ("Held for", oldest.pickup_on.isoformat()),
                ("Lapses", oldest.expires_on.isoformat()),
            ]
        ),
        paragraph(
            "We are still holding this stock against your word. "
            "Tell us when you are coming and we will keep it; after the day it lapses it goes back "
            "into the pool for the next customer."
        ),
    ]
    body.extend(
        rows_table(
            ("PROMISE", "TYPE", "QUANTITY", "HELD FOR", "LATE"),
            [
                (
                    item.reservation_id,
                    item.type_code,
                    str(item.quantity),
                    item.pickup_on.isoformat(),
                    f"{item.days_late} day(s)",
                )
                for item in lines
            ],
        )
    )
    return page(title=f"Held stock {party_code}", heading="Stock held for you", lines=body), lines
