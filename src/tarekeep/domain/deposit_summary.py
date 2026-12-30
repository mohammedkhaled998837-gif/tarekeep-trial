"""One page for the deposit: what was charged, what came in, and what stands.

The reports each answer one question and the operator reads four of them to answer "where
are we". This puts the period's movement and the position it left on one page: charged,
collected, refunded, cash held at the end, deposit owed at the end, and the gap between the
last two, which is the number a month-end actually has to explain.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.collection_rate import collection_rate
from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.settlement_queries import cash_held_as_of


@dataclass(frozen=True)
class DepositSummary:
    """A period of deposit money, and the position it left behind."""

    since: date
    until: date
    charged_cents: int
    collected_cents: int
    refunded_cents: int
    held_cents: int
    owed_cents: int

    @property
    def net_moved_cents(self) -> int:
        """What the period added to the cash on the books."""
        return self.collected_cents - self.refunded_cents

    @property
    def gap_cents(self) -> int:
        """Cash held less deposit owed: what a month-end has to explain."""
        return self.held_cents - self.owed_cents

    def payload(self) -> dict[str, object]:
        """The summary as the JSON surface shows it."""
        return {
            "since": to_iso_date(self.since),
            "until": to_iso_date(self.until),
            "charged_cents": self.charged_cents,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "net_moved_cents": self.net_moved_cents,
            "held_cents": self.held_cents,
            "owed_cents": self.owed_cents,
            "gap_cents": self.gap_cents,
        }


def deposit_summary(connection: sqlite3.Connection, *, since: date, until: date) -> DepositSummary:
    """Read the period's deposit movement and the position it left on ``until``."""
    reading = collection_rate(connection, since=since, until=until)
    owed = 0
    # The same party appears once per type in the liability map, so its cash is read once
    # per distinct party rather than once per row.
    held = 0
    seen: set[str] = set()
    for (party_id, _type_id), (_quantity, value) in liability_as_of(connection, on=until).items():
        owed += value
        if party_id in seen:
            continue
        seen.add(party_id)
        held += cash_held_as_of(connection, on=until, party_id=party_id)
    return DepositSummary(
        since=since,
        until=until,
        charged_cents=reading.charged_cents,
        collected_cents=reading.collected_cents,
        refunded_cents=reading.refunded_cents,
        held_cents=held,
        owed_cents=owed,
    )
