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

from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.domain.settlement_queries import cash_held_as_of, live_refunded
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
    held_cents: int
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
    row = connection.execute(
        f"""
        SELECT id, amount_cents, occurred_on, method
        FROM settlements
        WHERE party_id = :party AND {live_refunded("settlements", ":on")}
          AND occurred_on <= :on AND (:id IS NULL OR id = :id)
        ORDER BY occurred_on DESC, recorded_at DESC, id DESC LIMIT 1
        """,
        {"id": settlement_id, "party": party_id, "on": on.isoformat()},
    ).fetchone()
    if row is None:
        raise InputError(
            f"no refund is recorded for {party_code} to write a note for",
            code="settlement.not_found",
            party=party_code,
        )
    facts = RefundFacts(
        settlement_id=str(row[0]),
        held_cents=cash_held_as_of(connection, party_id=party_id, on=on),
        amount_cents=int(row[1]),
        on=date.fromisoformat(str(row[2])),
        method=None if row[3] is None else str(row[3]),
    )
    codes = dict(connection.execute("SELECT id, code FROM container_types"))
    lots = tuple(
        sorted(
            (
                RemainingLot(type_code=codes[type_id], quantity=qty, value_cents=value)
                for (owner, type_id), (qty, value) in liability_as_of(connection, on=on).items()
                if owner == party_id
            ),
            key=lambda lot: lot.type_code,
        )
    )
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Deposit handed back"),
        *detail_list(
            [
                ("Paid on", facts.on.isoformat()),
                ("Amount", format_cents(facts.amount_cents)),
                ("Method", facts.method or "not recorded"),
                ("Deposit still held", format_cents(facts.held_cents)),
            ]
        ),
        paragraph(
            "This is the refund recorded against your account. "
            "The stock below carries its own deposit value."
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
