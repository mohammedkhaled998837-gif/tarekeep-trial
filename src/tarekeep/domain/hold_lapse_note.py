"""The note that warns a customer their hold is about to lapse.

A hold that runs out quietly is a promise the depot broke without saying so, and the customer finds
out when the stock is gone. This writes the warning: what is held, the day it lapses and how many
days are left, so the stock goes out or the hold is dropped with the customer told in advance.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holds_due import holds_due
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.errors import InputError


@dataclass(frozen=True)
class LapsingHold:
    """One of the customer's holds that is running out."""

    reservation_id: str
    type_code: str
    quantity: int
    expires_on: date
    days_left: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "reservation": self.reservation_id,
            "type": self.type_code,
            "quantity": self.quantity,
            "expires_on": self.expires_on.isoformat(),
            "days_left": self.days_left,
        }


def hold_lapse_note(
    connection: sqlite3.Connection,
    *,
    party_code: str,
    party_name: str,
    on: date,
    within_days: int,
) -> tuple[str, tuple[LapsingHold, ...]]:
    """The warning for one customer's holds, and the holds it names."""
    lines = tuple(
        LapsingHold(
            reservation_id=item.reservation_id,
            type_code=item.type_code,
            quantity=item.quantity,
            expires_on=item.expires_on,
            days_left=item.days_left(on),
        )
        for item in holds_due(connection, on=on, within_days=within_days)
        if item.party_code == party_code
    )
    if not lines:
        raise InputError(
            f"{party_code} has no hold running out in the next {within_days} day(s)",
            code="reservation.none_due",
            party=party_code,
        )
    soonest = min(lines, key=lambda item: item.expires_on)
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("A hold is running out"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Holds", str(len(lines))),
                ("First to lapse", soonest.expires_on.isoformat()),
                ("Days left", str(soonest.days_left)),
            ]
        ),
        paragraph(
            "We are holding this stock for you until the day shown. "
            "Tell us before then and we will keep it out of the pool; "
            "after it we cannot promise it."
        ),
    ]
    body.extend(
        rows_table(
            ("PROMISE", "TYPE", "QUANTITY", "LAPSES", "DAYS LEFT"),
            [
                (
                    item.reservation_id,
                    item.type_code,
                    str(item.quantity),
                    item.expires_on.isoformat(),
                    str(item.days_left),
                )
                for item in lines
            ],
        )
    )
    return page(
        title=f"Hold lapsing {party_code}", heading="A hold is running out", lines=body
    ), lines
