"""The notice that tells a customer what was written off against them.

A customer finds out that four of their crates were written off when the statement arrives and the
deposit does not match their own count. This writes the page that closes that gap: the day, the
type, how it left and what the deposit on it came to, so the charge arrives with its reason beside
it rather than a quarter later.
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
from tarekeep.domain.losses import loss_reading
from tarekeep.money import format_cents

HOW = {"loss": "lost", "damage": "damaged", "scrap": "scrapped"}


@dataclass(frozen=True)
class WrittenOff:
    """One movement that took a customer's stock out of the pool."""

    on: date
    type_code: str
    kind: str
    quantity: int
    rate_cents: int

    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "on": self.on.isoformat(),
            "type": self.type_code,
            "how": HOW.get(self.kind, self.kind),
            "quantity": self.quantity,
            "rate_cents": self.rate_cents,
            "value_cents": self.value_cents,
        }


def loss_notice(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    since: date,
    until: date,
) -> tuple[str, tuple[WrittenOff, ...]]:
    """The notice for one customer's period, and the movements it names."""
    lines = tuple(
        WrittenOff(
            on=date.fromisoformat(row["occurred_on"]),
            type_code=row["type_code"],
            kind=row["kind"],
            quantity=row["units"],
            rate_cents=row["rate"],
            value_cents=row["amount"],
        )
        for row in loss_reading(connection, party_id=party_id, since=since, until=until)
    )
    total = sum(item.value_cents for item in lines)
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Stock written off"),
        *detail_list(
            [
                ("From", since.isoformat()),
                ("To", until.isoformat()),
                ("Containers", str(sum(item.quantity for item in lines if item.kind == "loss"))),
                ("Deposit credited" if total < 0 else "Deposit charged", format_cents(abs(total))),
            ]
        ),
        paragraph(
            "Lost containers forfeit their original deposit. Damaged containers are uncharged. "
            "Negative amounts restore deposits for earlier losses."
        ),
    ]
    if lines:
        body.extend(
            rows_table(
                ("DAY", "TYPE", "HOW", "QUANTITY", "DEPOSIT"),
                [
                    (
                        item.on.isoformat(),
                        item.type_code,
                        HOW.get(item.kind, item.kind),
                        str(item.quantity),
                        format_cents(item.value_cents),
                    )
                    for item in lines
                ],
            )
        )
    else:
        body.append(paragraph("Nothing of yours was written off in this period."))
    return page(title=f"Written off {party_code}", heading="Stock written off", lines=body), lines
