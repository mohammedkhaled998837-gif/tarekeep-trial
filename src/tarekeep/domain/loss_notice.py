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

from tarekeep.clock import to_iso_date
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.domain.rate_lookup import list_rates, rate_on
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

    @property
    def value_cents(self) -> int:
        """What the deposit on this quantity came to."""
        return self.rate_cents * self.quantity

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
    rates = list_rates(connection)
    rows = connection.execute(
        """
        SELECT m.occurred_on, t.code, t.id, m.kind, m.quantity
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        WHERE m.from_party_id = :party
          AND m.kind IN ('loss', 'damage', 'scrap')
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        ORDER BY m.occurred_on, t.code
        """,
        {"party": party_id, "since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    lines = tuple(
        WrittenOff(
            on=date.fromisoformat(str(row[0])),
            type_code=str(row[1]),
            kind=str(row[3]),
            quantity=int(row[4]),
            rate_cents=rate_on(rates.get(str(row[2])), date.fromisoformat(str(row[0]))),
        )
        for row in rows
    )
    total = sum(item.value_cents for item in lines)
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Stock written off"),
        *detail_list(
            [
                ("From", since.isoformat()),
                ("To", until.isoformat()),
                ("Containers", str(sum(item.quantity for item in lines))),
                ("Deposit charged", format_cents(total)),
            ]
        ),
        paragraph(
            "These are the containers of ours that came back damaged, were lost or were scrapped, "
            "and what the deposit on them came to. The same charge is on your statement."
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
