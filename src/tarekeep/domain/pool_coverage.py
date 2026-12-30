"""How much of the pool the customers' money actually covers.

The depot's own money is in the crates. What protects it is the deposit held against them:
when cash held covers the pool's value the yard is financed by its customers, and when it does
not, the difference is the operator's own capital standing in the rain. This reads the two
totals side by side, per type and overall.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.container_value import pool_value_as_of
from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.settlement_queries import cash_held_as_of


@dataclass(frozen=True)
class Coverage:
    """The pool's value against the deposit money held against it."""

    pool_value_cents: int
    deposit_owed_cents: int
    cash_held_cents: int

    @property
    def uncovered_cents(self) -> int:
        """Pool value not covered by deposit money: the operator's own capital."""
        return max(0, self.pool_value_cents - self.cash_held_cents)

    @property
    def share(self) -> float:
        """The part of the pool the customers' money covers."""
        return 1.0 if self.pool_value_cents <= 0 else self.cash_held_cents / self.pool_value_cents

    def payload(self) -> dict[str, object]:
        """The reading as the JSON surface shows it."""
        return {
            "pool_value_cents": self.pool_value_cents,
            "deposit_owed_cents": self.deposit_owed_cents,
            "cash_held_cents": self.cash_held_cents,
            "uncovered_cents": self.uncovered_cents,
            "share": round(self.share, 4),
        }


def pool_coverage(connection: sqlite3.Connection, *, on: date) -> Coverage:
    """Read the pool's value against the deposit money held on a day.

    All three sides are read on the day: the pool is the stock the depot held then at the
    prices in force then, so a page about last quarter is not scored against containers bought
    since.
    """
    pool = pool_value_as_of(connection, on=on)
    owed = sum(
        value for (_party, _type), (_qty, value) in liability_as_of(connection, on=on).items()
    )
    seen: set[str] = set()
    held = 0
    for party_id, _type_id in liability_as_of(connection, on=on):
        if party_id in seen:
            continue
        seen.add(party_id)
        held += cash_held_as_of(connection, on=on, party_id=party_id)
    return Coverage(pool_value_cents=pool, deposit_owed_cents=owed, cash_held_cents=held)
