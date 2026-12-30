"""The note that goes with money handed back.

A refund that arrives with no page is a number in a bank feed the customer has to take on trust.
This writes the note for one refund: what was handed back, the day, how it moved, and what the
deposit still stands at afterwards, so the balance the customer reads matches the one the depot
keeps.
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
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@dataclass(frozen=True)
class RemainingLot:
    """One type the customer still holds after the refund."""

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


@dataclass(frozen=True)
class RefundFacts:
    """The refund the note is written for."""

    settlement_id: str
    amount_cents: int
    on: date
    method: str | None

    def payload(self) -> dict[str, object]:
        """The refund as the JSON surface shows it."""
        return {
            "settlement": self.settlement_id,
            "amount_cents": self.amount_cents,
            "on": self.on.isoformat(),
            "method": self.method,
        }


def refund_note(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    on: date,
    settlement_id: str | None = None,
) -> tuple[str, RefundFacts, tuple[RemainingLot, ...]]:
    """The note for one refund, the refund it names, and what the customer still holds."""
    if settlement_id is None:
        row = connection.execute(
            """
            SELECT id, amount_cents, occurred_on, method
            FROM settlements
            WHERE party_id = :party AND kind = 'refunded' AND occurred_on <= :on
            ORDER BY occurred_on DESC, recorded_at DESC
            LIMIT 1
            """,
            {"party": party_id, "on": on.isoformat()},
        ).fetchone()
    else:
        row = connection.execute(
            """
            SELECT id, amount_cents, occurred_on, method
            FROM settlements
            WHERE id = :id AND party_id = :party AND kind = 'refunded'
            """,
            {"id": settlement_id, "party": party_id},
        ).fetchone()
    if row is None:
        raise InputError(
            f"no refund is recorded for {party_code} to write a note for",
            code="settlement.not_found",
            party=party_code,
        )
    facts = RefundFacts(
        settlement_id=str(row[0]),
        amount_cents=int(row[1]),
        on=date.fromisoformat(str(row[2])),
        method=None if row[3] is None else str(row[3]),
    )
    lots = tuple(
        RemainingLot(type_code=str(item[0]), quantity=int(item[1]), value_cents=int(item[2]))
        for item in connection.execute(
            """
            SELECT t.code, SUM(h.quantity_outstanding),
                   SUM(h.quantity_outstanding * h.rate_cents)
            FROM deposit_holdings AS h
            JOIN container_types AS t ON t.id = h.type_id
            WHERE h.party_id = :party AND h.quantity_outstanding > 0 AND h.issued_on <= :on
            GROUP BY t.id
            ORDER BY t.code
            """,
            {"party": party_id, "on": on.isoformat()},
        ).fetchall()
    )
    held = sum(lot.value_cents for lot in lots)
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Deposit handed back"),
        *detail_list(
            [
                ("Paid on", facts.on.isoformat()),
                ("Amount", format_cents(facts.amount_cents)),
                ("Method", facts.method or "not recorded"),
                ("Deposit still held", format_cents(held)),
            ]
        ),
        paragraph(
            "This is the refund recorded against your account. "
            "The deposit still held is the stock you have with us today."
        ),
    ]
    if lots:
        body.extend(
            rows_table(
                ("TYPE", "QUANTITY", "DEPOSIT"),
                [(lot.type_code, str(lot.quantity), format_cents(lot.value_cents)) for lot in lots],
            )
        )
    else:
        body.append(paragraph("Nothing of ours is out with you after this refund."))
    return (
        page(title=f"Refund {party_code}", heading="Deposit handed back", lines=body),
        facts,
        lots,
    )
