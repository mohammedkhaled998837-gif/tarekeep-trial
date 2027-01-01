"""The receipt a customer gets when their containers come back.

A driver takes twenty crates off a van and the customer's only record is the driver's word. This
writes the receipt for what actually came back: the day, the type, the quantity and the deposit that
comes off the account because of it, so the count the customer keeps matches the ledger that day
rather than at the next statement.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.domain.movement_records import live_movement
from tarekeep.domain.rate_lookup import list_rates, rate_on
from tarekeep.money import format_cents


@dataclass(frozen=True)
class ReturnedLine:
    """One movement that brought a customer's stock back."""

    on: date
    type_code: str
    quantity: int
    rate_cents: int

    @property
    def value_cents(self) -> int:
        """What comes off the deposit because of this return."""
        return self.rate_cents * self.quantity

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "on": self.on.isoformat(),
            "type": self.type_code,
            "quantity": self.quantity,
            "rate_cents": self.rate_cents,
            "value_cents": self.value_cents,
        }


def intake_receipt(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    since: date,
    until: date,
) -> tuple[str, tuple[ReturnedLine, ...]]:
    """The receipt for one customer's returns, and the movements it names."""
    rates = list_rates(connection)
    rows = connection.execute(
        f"""
        SELECT m.occurred_on, t.code, t.id, m.quantity
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        WHERE m.from_party_id = :party AND m.kind = 'return' AND {live_movement("m", ":until")}
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        ORDER BY m.occurred_on, t.code
        """,
        {"party": party_id, "since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    lines = tuple(
        ReturnedLine(
            on=date.fromisoformat(str(row[0])),
            type_code=str(row[1]),
            quantity=int(row[3]),
            rate_cents=rate_on(rates.get(str(row[2])), date.fromisoformat(str(row[0]))),
        )
        for row in rows
    )
    total = sum(item.value_cents for item in lines)
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Stock received back"),
        *detail_list(
            [
                ("From", since.isoformat()),
                ("To", until.isoformat()),
                ("Containers", str(sum(item.quantity for item in lines))),
                ("Deposit released", format_cents(total)),
            ]
        ),
        paragraph(
            "This is what came back from you and the deposit it releases. "
            "Your statement will show the same figures."
        ),
    ]
    if lines:
        body.extend(
            rows_table(
                ("DAY", "TYPE", "QUANTITY", "DEPOSIT"),
                [
                    (
                        item.on.isoformat(),
                        item.type_code,
                        str(item.quantity),
                        format_cents(item.value_cents),
                    )
                    for item in lines
                ],
            )
        )
    else:
        body.append(paragraph("Nothing came back from you in this period."))
    return page(
        title=f"Stock received {party_code}", heading="Stock received back", lines=body
    ), lines
