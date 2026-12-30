"""The note that confirms a promise to a customer.

A reservation is a promise the customer usually hears about by phone and forgets by the day.
This writes the page they can keep: what is held, for which day, how long the hold stands, and
what it will carry in deposit, so the day is not a surprise.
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
)
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@dataclass(frozen=True)
class PromiseFacts:
    """What one promise says."""

    reservation_id: str
    party_code: str
    party_label: str
    type_code: str
    quantity: int
    pickup_day: date
    hold_until: date
    rate_cents: int

    @property
    def value_cents(self) -> int:
        """What the promised stock carries at the list rate."""
        return self.rate_cents * self.quantity


def promise_note(
    connection: sqlite3.Connection, *, reservation_id: str
) -> tuple[str, PromiseFacts]:
    """The note for one promise, and the facts on it."""
    row = connection.execute(
        """
        SELECT r.id, p.code, p.name, t.code, r.quantity, r.pickup_on, r.expires_on,
               COALESCE((SELECT dr.deposit_cents FROM deposit_rates AS dr
                         WHERE dr.container_type_id = t.id AND dr.effective_from <= r.pickup_on
                         ORDER BY dr.effective_from DESC, dr.id DESC LIMIT 1), 0)
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        JOIN container_types AS t ON t.id = r.type_id
        WHERE r.id = :id
        """,
        {"id": reservation_id},
    ).fetchone()
    if row is None:
        raise InputError(
            f"no reservation matches {reservation_id!r}",
            code="reservation.not_found",
            reservation=reservation_id,
        )
    facts = PromiseFacts(
        reservation_id=str(row[0]),
        party_code=str(row[1]),
        party_label=str(row[2]),
        type_code=str(row[3]),
        quantity=int(row[4]),
        pickup_day=date.fromisoformat(str(row[5])),
        hold_until=date.fromisoformat(str(row[6])),
        rate_cents=int(row[7]),
    )
    body: list[str] = [
        paragraph(f"{facts.party_label} ({facts.party_code})"),
        heading_line("Stock promised"),
        paragraph(
            "The containers below are held for you until the day shown. Ring the depot if the "
            "day has to move."
        ),
    ]
    body.extend(
        detail_list(
            [
                ("Promise", facts.reservation_id),
                ("Type", facts.type_code),
                ("Quantity", str(facts.quantity)),
                ("Pickup day", facts.pickup_day.isoformat()),
                ("Hold stands until", facts.hold_until.isoformat()),
                ("Deposit at the list rate", format_cents(facts.value_cents)),
            ]
        )
    )
    body.append(paragraph("Issued by the depot."))
    title = f"Promise {facts.reservation_id} - {facts.party_code}"
    return page(title=title, heading="Stock promised", lines=body), facts
