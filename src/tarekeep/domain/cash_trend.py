"""The deposit cash against the deposit owed, month by month.

Reconciliation answers that question for today. A month-end close asks it about a
month that has already closed, and the two halves have to be read on the same day or
the gap means nothing: cash collected in December against stock that was out in
November is a difference nobody can explain. Both halves here are cut off at the same
month end, and the day reading is the one the liability reports already use.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.liability_trend import MIN_POINTS_FOR_A_CHANGE, month_ends
from tarekeep.domain.settlement_queries import cash_held_as_of


@dataclass(frozen=True)
class CashPoint:
    """One month end: the cash held, the deposit owed, and the gap between them."""

    on: date
    held_cents: int
    owed_cents: int

    @property
    def difference_cents(self) -> int:
        """Held less owed: positive is cash on hand, negative is deposit on account."""
        return self.held_cents - self.owed_cents


@dataclass(frozen=True)
class CashTrend:
    """Month-end readings, oldest first."""

    points: tuple[CashPoint, ...]

    @property
    def last(self) -> CashPoint | None:
        return self.points[-1] if self.points else None

    @property
    def moved_cents(self) -> int:
        """How far the gap moved between the first point and the last."""
        if len(self.points) < MIN_POINTS_FOR_A_CHANGE:
            return 0
        return self.points[-1].difference_cents - self.points[0].difference_cents


def cash_trend(
    connection: sqlite3.Connection, *, upto: date, months: int, party_id: str | None = None
) -> CashTrend:
    """Read both halves of the deposit at each month end, up to ``upto``."""
    points: list[CashPoint] = []
    for on in month_ends(upto=upto, months=months):
        owed = sum(
            value
            for (held_party, _), (_, value) in liability_as_of(connection, on=on).items()
            if party_id is None or held_party == party_id
        )
        points.append(
            CashPoint(
                on=on,
                held_cents=cash_held_as_of(connection, on=on, party_id=party_id),
                owed_cents=owed,
            )
        )
    return CashTrend(points=tuple(points))
