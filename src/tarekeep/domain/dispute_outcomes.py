"""How the statement disputes were decided.

An open dispute is a queue; the decided ones are the record of who wins arguments. Read
together they say something the queue cannot: whether the desk is finding real mistakes
or talking customers out of them, and how much money each answer carried. This counts a
period's decisions by outcome with the value behind each.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date

UPHELD = "upheld"
REJECTED = "rejected"


@dataclass(frozen=True)
class Outcome:
    """One way the period's disputes were decided."""

    status: str
    disputes: int
    value_cents: int
    parties: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "outcome": self.status,
            "disputes": self.disputes,
            "value_cents": self.value_cents,
            "parties": self.parties,
        }


@dataclass(frozen=True)
class DisputeOutcomes:
    """The period's decided disputes, split by how they went."""

    since: date
    until: date
    outcomes: tuple[Outcome, ...]

    @property
    def decided(self) -> int:
        """How many disputes were decided."""
        return sum(item.disputes for item in self.outcomes)

    @property
    def value_cents(self) -> int:
        """What the statements behind those decisions carried."""
        return sum(item.value_cents for item in self.outcomes)


def dispute_outcomes(
    connection: sqlite3.Connection, *, since: date, until: date
) -> DisputeOutcomes:
    """Read the disputes decided between two days, upheld first."""
    rows = connection.execute(
        """
        SELECT d.status, COUNT(*), COALESCE(SUM(s.closing_value_cents), 0),
               COUNT(DISTINCT s.party_id)
        FROM statement_disputes AS d
        JOIN statements AS s ON s.id = d.statement_id
        WHERE d.status IN (:upheld, :rejected)
          AND date(d.resolved_at) >= :since AND date(d.resolved_at) <= :until
        GROUP BY d.status
        ORDER BY d.status DESC
        """,
        {
            "upheld": UPHELD,
            "rejected": REJECTED,
            "since": to_iso_date(since),
            "until": to_iso_date(until),
        },
    ).fetchall()
    return DisputeOutcomes(
        since=since,
        until=until,
        outcomes=tuple(
            Outcome(
                status=str(row[0]),
                disputes=int(row[1]),
                value_cents=int(row[2]),
                parties=int(row[3]),
            )
            for row in rows
        ),
    )
