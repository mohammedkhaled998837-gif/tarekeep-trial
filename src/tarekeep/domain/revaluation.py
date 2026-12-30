"""What the outstanding deposit would be worth at a different rate.

The book carries every lot at the rate it was issued at, because that is the money
the operator owes back: a rate rise does not reprice what is already out, it prices
the next issue. So a depot asking "if kegs go to thirty-five, how much more would we
be holding?" is asking about a hypothetical book, and the answer belongs beside the
real one rather than in it. Nothing here writes a rate; announcing one is
:mod:`tarekeep.domain.deposit_rates`.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.money import require_amount_range


@dataclass(frozen=True)
class RevaluationLine:
    """One party's holding of one type, at the book rate and at a proposed one."""

    party_id: str
    quantity: int
    book_cents: int
    at_rate_cents: int

    @property
    def delta_cents(self) -> int:
        """What the book would move by for this party, positive on a rise."""
        return self.at_rate_cents - self.book_cents


@dataclass(frozen=True)
class Revaluation:
    """The whole outstanding holding of one type under a proposed rate."""

    type_id: str
    new_rate_cents: int
    on: date
    lines: tuple[RevaluationLine, ...]

    @property
    def quantity(self) -> int:
        return sum(line.quantity for line in self.lines)

    @property
    def book_cents(self) -> int:
        return sum(line.book_cents for line in self.lines)

    @property
    def at_rate_cents(self) -> int:
        return sum(line.at_rate_cents for line in self.lines)

    @property
    def delta_cents(self) -> int:
        return self.at_rate_cents - self.book_cents


def revaluation(
    connection: sqlite3.Connection,
    *,
    type_id: str,
    new_rate_cents: int,
    on: date,
) -> Revaluation:
    """Value the outstanding holding of one type at a rate it was never issued at.

    The quantities are the ones the day had, so the same report can be asked about a
    closed period; they come from ``liability_as_of``, which owns the per-date rule.
    """
    require_amount_range(new_rate_cents, field="rate")
    lines: list[RevaluationLine] = []
    for (party_id, held_type_id), (quantity, book_cents) in sorted(
        liability_as_of(connection, on=on).items()
    ):
        if held_type_id != type_id:
            continue
        lines.append(
            RevaluationLine(
                party_id=party_id,
                quantity=quantity,
                book_cents=book_cents,
                at_rate_cents=quantity * new_rate_cents,
            )
        )
    return Revaluation(
        type_id=type_id,
        new_rate_cents=new_rate_cents,
        on=on,
        lines=tuple(lines),
    )
