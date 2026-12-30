"""The page a rep reads in the van before walking into a customer.

Five reports answer five questions about one customer, and nobody opens five before a visit. This
builds the brief: what they hold and what it is worth, the cash we hold, the balance, the promises
running out, the stock out too long and the queries still open, on one sheet.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.dispute_load import open_disputes
from tarekeep.domain.holding_queries import outstanding_by_type
from tarekeep.domain.holds_due import holds_due
from tarekeep.domain.late_returns import late_returns
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.domain.settlement_queries import cash_held_as_of
from tarekeep.money import format_cents

LATE_AFTER_DAYS = 30


@dataclass(frozen=True)
class HeldType:
    """One type the customer holds on the day of the visit."""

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
class BriefFacts:
    """What the visit is about, counted."""

    stock_cents: int
    cash_cents: int
    promises_due: int
    late_lots: int
    open_queries: int

    @property
    def balance_cents(self) -> int:
        """Cash held less the deposit the stock carries."""
        return self.cash_cents - self.stock_cents

    def payload(self) -> dict[str, object]:
        """The brief as the JSON surface shows it."""
        return {
            "stock_cents": self.stock_cents,
            "cash_cents": self.cash_cents,
            "balance_cents": self.balance_cents,
            "promises_due": self.promises_due,
            "late_lots": self.late_lots,
            "open_queries": self.open_queries,
        }


def visit_brief(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    on: date,
    within_days: int = 14,
) -> tuple[str, BriefFacts, tuple[HeldType, ...]]:
    """The brief for one customer, what it comes to, and the stock it lists."""
    codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT id, code FROM container_types").fetchall()
    }
    held = tuple(
        HeldType(
            type_code=codes.get(type_id, type_id),
            quantity=quantity,
            value_cents=value,
        )
        for type_id, (quantity, value) in sorted(
            outstanding_by_type(connection, party_id=party_id).items()
        )
    )
    cash = cash_held_as_of(connection, on=on, party_id=party_id)
    promises = [
        item
        for item in holds_due(connection, on=on, within_days=within_days)
        if item.party_code == party_code
    ]
    late = [
        item
        for item in late_returns(connection, today=on, over_days=LATE_AFTER_DAYS)
        if item.party_code == party_code
    ]
    queries = [
        item for item in open_disputes(connection, today=on) if item.party_code == party_code
    ]
    facts = BriefFacts(
        stock_cents=sum(item.value_cents for item in held),
        cash_cents=cash,
        promises_due=len(promises),
        late_lots=len(late),
        open_queries=len(queries),
    )
    if facts.balance_cents > 0:
        standing = f"{format_cents(facts.balance_cents)} in their favour"
    elif facts.balance_cents < 0:
        standing = f"{format_cents(-facts.balance_cents)} owed to us"
    else:
        standing = "level"
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Before you walk in"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Deposit on stock held", format_cents(facts.stock_cents)),
                ("Cash we hold", format_cents(facts.cash_cents)),
                ("Where they stand", standing),
                ("Promises running out", str(facts.promises_due)),
                ("Lots out too long", str(facts.late_lots)),
                ("Queries still open", str(facts.open_queries)),
            ]
        ),
    ]
    if held:
        body.extend(
            rows_table(
                ("TYPE", "QUANTITY", "DEPOSIT"),
                [
                    (item.type_code, str(item.quantity), format_cents(item.value_cents))
                    for item in held
                ],
            )
        )
    else:
        body.append(paragraph("Nothing of ours is out with them today."))
    if promises:
        body.extend(
            rows_table(
                ("PROMISE", "TYPE", "QUANTITY", "LAPSES"),
                [
                    (
                        item.reservation_id,
                        item.type_code,
                        str(item.quantity),
                        item.expires_on.isoformat(),
                    )
                    for item in promises
                ],
            )
        )
    if late:
        body.extend(
            rows_table(
                ("TYPE", "QUANTITY", "OUT SINCE", "DAYS"),
                [
                    (
                        item.type_code,
                        str(item.quantity),
                        item.issued_on.isoformat(),
                        str(item.days_out),
                    )
                    for item in late
                ],
            )
        )
    if queries:
        body.extend(
            rows_table(
                ("QUERY", "STATEMENT", "RAISED", "DAYS"),
                [
                    (
                        item.dispute_id,
                        item.statement_id,
                        item.raised_on.isoformat(),
                        str(item.days_open),
                    )
                    for item in queries
                ],
            )
        )
    return (
        page(title=f"Visit brief {party_code}", heading="Before you walk in", lines=body),
        facts,
        held,
    )
