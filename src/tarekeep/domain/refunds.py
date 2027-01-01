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

from tarekeep.domain.parties import list_parties
from tarekeep.domain.settlement_queries import COLLECTED, positions_as_of, settlements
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
    accounts = positions_as_of(connection, on=on)
    lines: list[RefundLine] = []
    for party in list_parties(connection, tag=tag, include_inactive=True):
        if party_id is not None and party.id != party_id:
            continue
        account = accounts.get(party.id)
        if account is None or account.difference_cents <= 0 or account.difference_cents < min_cents:
            continue
        history = settlements(connection, party_id=party.id, period_end=on, live_only=True)
        lines.append(
            RefundLine(
                party_code=party.code,
                refundable_cents=account.difference_cents,
                since=_oldest_open_collection(history, account.forfeited_cents),
            )
        )
    return Refunds(on=on, lines=tuple(sorted(lines, key=lambda line: line.party_code)))


def _oldest_open_collection(history: list[Settlement], forfeited: int) -> date | None:
    """The date of the earliest payment still not handed back, oldest money first."""
    refunded = forfeited + sum(entry.amount_cents for entry in history if entry.kind != COLLECTED)
    for entry in history:
        if entry.kind != COLLECTED:
            continue
        if refunded >= entry.amount_cents:
            refunded -= entry.amount_cents
            continue
        return entry.occurred_on
    return None
