"""Which customers the operator is sitting on money for, and for how long.

Reconciliation shows the gap per party, which is what a month-end has to explain.
The payout list is a narrower question: who has paid more than the deposit they owe,
how much of it is refundable, and how long that money has been here. The last part is
the one nobody can answer from a balance, because a balance has no dates in it.

Refunds are not linked to the collection they pay back, so the answer assumes the
oldest money goes back first - the same rule the lots use for returns, and the one a
customer would expect if they asked why their refund was small.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.parties import list_parties
from tarekeep.domain.settlement_queries import COLLECTED, settlements
from tarekeep.spec.models import Settlement


@dataclass(frozen=True)
class RefundLine:
    """One party's refundable cash, and the day the oldest unreturned payment came in."""

    party_code: str
    refundable_cents: int
    since: date | None

    def age_days(self, on: date) -> int | None:
        """How long the oldest unreturned payment has been held, in days."""
        if self.since is None:
            return None
        return (on - self.since).days


@dataclass(frozen=True)
class Refunds:
    """The payout list: every party holding more cash than deposit owed."""

    on: date
    lines: tuple[RefundLine, ...]

    @property
    def total_cents(self) -> int:
        return sum(line.refundable_cents for line in self.lines)


def refunds(
    connection: sqlite3.Connection,
    *,
    on: date,
    min_cents: int = 0,
    party_id: str | None = None,
    tag: str | None = None,
) -> Refunds:
    """Read what is refundable on a day, oldest money first in each party's queue."""
    tagged: set[str] | None = None
    if tag is not None and tag.strip():
        tagged = {
            str(row[0])
            for row in connection.execute(
                "SELECT party_id FROM party_tags WHERE tag = ?",
                (" ".join(tag.split()).lower(),),
            ).fetchall()
        }
    owed_by_party: dict[str, int] = {}
    for (held_party, _), (_, value) in liability_as_of(connection, on=on).items():
        owed_by_party[held_party] = owed_by_party.get(held_party, 0) + value
    lines: list[RefundLine] = []
    for party in list_parties(connection):
        if party_id is not None and party.id != party_id:
            continue
        if tagged is not None and party.id not in tagged:
            continue
        history = settlements(connection, party_id=party.id, period_end=on)
        held = sum(
            entry.amount_cents if entry.kind == COLLECTED else -entry.amount_cents
            for entry in history
        )
        refundable = held - owed_by_party.get(party.id, 0)
        if refundable <= 0 or refundable < min_cents:
            continue
        lines.append(
            RefundLine(
                party_code=party.code,
                refundable_cents=refundable,
                since=_oldest_open_collection(history),
            )
        )
    return Refunds(on=on, lines=tuple(sorted(lines, key=lambda line: line.party_code)))


def _oldest_open_collection(history: list[Settlement]) -> date | None:
    """The date of the earliest payment still not handed back, oldest money first."""
    refunded = sum(entry.amount_cents for entry in history if entry.kind != COLLECTED)
    for entry in history:
        if entry.kind != COLLECTED:
            continue
        if refunded >= entry.amount_cents:
            refunded -= entry.amount_cents
            continue
        return entry.occurred_on
    return None
