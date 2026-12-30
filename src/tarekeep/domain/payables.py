"""How long the operator has been holding money it owes back.

The payout list says who is owed money; this says how long each of them has been
waiting. It is the same ageing idea the deposit report uses, pointed at the other side
of the book: money taken and not yet handed back is a customer who will ring, and the
one who has been waiting six months rings first. The buckets are the ones
:mod:`tarekeep.domain.ageing` already uses, so the two reports speak the same language
and an operator does not have to hold two scales in their head.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.ageing import BUCKETS, bucket_for
from tarekeep.domain.refunds import RefundLine, refunds


@dataclass(frozen=True)
class PayableLine:
    """One party's refundable cash, aged by how long the oldest payment has waited."""

    party_code: str
    refundable_cents: int
    since: date | None
    age_days: int | None

    @property
    def bucket(self) -> str:
        """The bucket this party's money sits in; a party with no dated payment is 0-30."""
        return bucket_for(self.age_days or 0)


@dataclass(frozen=True)
class Payables:
    """The aged payout list, and the total waiting in each bucket."""

    on: date
    lines: tuple[PayableLine, ...]

    @property
    def total_cents(self) -> int:
        return sum(line.refundable_cents for line in self.lines)

    @property
    def buckets(self) -> dict[str, int]:
        totals = {label: 0 for label, _ in BUCKETS}
        for line in self.lines:
            totals[line.bucket] += line.refundable_cents
        return totals

    @property
    def oldest(self) -> PayableLine | None:
        dated = [line for line in self.lines if line.age_days is not None]
        if not dated:
            return None
        return max(dated, key=lambda line: line.age_days or 0)


def payables(
    connection: sqlite3.Connection,
    *,
    on: date,
    min_cents: int = 0,
    party_id: str | None = None,
    tag: str | None = None,
) -> Payables:
    """Age the refundable cash as it stood on a day."""
    payout = refunds(connection, on=on, min_cents=min_cents, party_id=party_id, tag=tag)
    return Payables(
        on=on,
        lines=tuple(
            PayableLine(
                party_code=line.party_code,
                refundable_cents=line.refundable_cents,
                since=line.since,
                age_days=line.age_days(on),
            )
            for line in _oldest_first(payout.lines, on)
        ),
    )


def _oldest_first(lines: tuple[RefundLine, ...], on: date) -> list[RefundLine]:
    """Longest wait first, because that is the order the calls come in."""
    return sorted(lines, key=lambda line: (-(line.age_days(on) or 0), line.party_code))
