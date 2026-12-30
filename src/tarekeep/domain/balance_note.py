"""The page that puts one customer's account on a single sheet.

Everything the depot knows about a customer is spread across movements, holdings and settlements,
and the customer who asks "where do I stand" gets an answer from whoever is at the counter that day.
This writes that answer: what they hold, what it is worth, what cash we hold and which way the
balance falls.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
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
class BalanceLine:
    """One type the customer holds on the day."""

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
class BalanceFacts:
    """What the account comes to on the day."""

    owed_cents: int
    cash_cents: int

    @property
    def standing_cents(self) -> int:
        """Cash held less the deposit the stock carries; positive means the depot holds extra."""
        return self.cash_cents - self.owed_cents

    def payload(self) -> dict[str, object]:
        """The balance as the JSON surface shows it."""
        return {
            "owed_cents": self.owed_cents,
            "cash_cents": self.cash_cents,
            "standing_cents": self.standing_cents,
        }


def balance_note(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    on: date,
) -> tuple[str, BalanceFacts, tuple[BalanceLine, ...]]:
    """The account page for one customer, what it comes to, and the stock it holds.

    The stock is what the customer held on the day the page is written for: a page dated last
    month that showed today's holdings would tell a customer they owe deposit for crates they
    had already given back when the page was dated.
    """
    type_codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT t.id, t.code FROM container_types AS t").fetchall()
    }
    held: dict[str, list[int]] = {}
    for holding in outstanding_as_of(connection, on=on):
        if holding.party_id != party_id:
            continue
        bucket = held.setdefault(type_codes[holding.type_id], [0, 0])
        bucket[0] += holding.quantity_outstanding
        bucket[1] += holding.quantity_outstanding * holding.rate_cents
    lines = tuple(
        BalanceLine(type_code=code, quantity=bucket[0], value_cents=bucket[1])
        for code, bucket in sorted(held.items())
    )
    cash = int(
        connection.execute(
            """
            SELECT COALESCE(SUM(CASE WHEN kind = 'collected'
                                     THEN amount_cents ELSE -amount_cents END), 0)
            FROM settlements
            WHERE party_id = :party AND occurred_on <= :on
            """,
            {"party": party_id, "on": to_iso_date(on)},
        ).fetchone()[0]
    )
    facts = BalanceFacts(owed_cents=sum(item.value_cents for item in lines), cash_cents=cash)
    standing = facts.standing_cents
    if standing > 0:
        position = f"{format_cents(standing)} in your favour"
    elif standing < 0:
        position = f"{format_cents(-standing)} owed to us"
    else:
        position = "level"
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Your account"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Deposit on stock held", format_cents(facts.owed_cents)),
                ("Cash we hold", format_cents(facts.cash_cents)),
                ("Where you stand", position),
            ]
        ),
        paragraph(
            "The deposit is what the stock still out with you carries at the rate it was charged. "
            "The cash is what you have paid us less what we have handed back."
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
    return page(title=f"Account {party_code}", heading="Your account", lines=body), facts, lines
