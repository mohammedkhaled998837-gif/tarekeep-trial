"""How the statements actually reached the customers.

A statement that was generated is not a statement that was handed over, and the way it
went out matters: a printed copy at the counter is argued with on the spot, one posted
to an address can sit unopened. This reads a period's handovers and counts them by the
way they went, so the desk can see whether the email address on file is doing any work.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date

UNRECORDED = "unrecorded"


@dataclass(frozen=True)
class DeliveryMethod:
    """One way the period's statements went out."""

    method: str
    deliveries: int
    parties: int
    statements: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "method": self.method,
            "deliveries": self.deliveries,
            "parties": self.parties,
            "statements": self.statements,
        }


@dataclass(frozen=True)
class DeliveryReading:
    """Every handover in the stretch, grouped by the way it went."""

    since: date
    until: date
    methods: tuple[DeliveryMethod, ...]

    @property
    def total(self) -> int:
        """How many statements were handed over."""
        return sum(method.deliveries for method in self.methods)

    def share(self, method: DeliveryMethod) -> float:
        """The part of the period's handovers this way carried."""
        return method.deliveries / self.total if self.total else 0.0


def deliveries_by_method(
    connection: sqlite3.Connection, *, since: date, until: date
) -> DeliveryReading:
    """Read the handovers between two days, busiest way first."""
    rows = connection.execute(
        """
        SELECT COALESCE(NULLIF(TRIM(d.method), ''), :unrecorded) AS went_by,
               COUNT(*),
               COUNT(DISTINCT s.party_id),
               COUNT(DISTINCT d.statement_id)
        FROM statement_deliveries AS d
        JOIN statements AS s ON s.id = d.statement_id
        WHERE d.delivered_on >= :since AND d.delivered_on <= :until
        GROUP BY went_by
        ORDER BY COUNT(*) DESC, went_by
        """,
        {
            "since": to_iso_date(since),
            "until": to_iso_date(until),
            "unrecorded": UNRECORDED,
        },
    ).fetchall()
    return DeliveryReading(
        since=since,
        until=until,
        methods=tuple(
            DeliveryMethod(
                method=str(row[0]),
                deliveries=int(row[1]),
                parties=int(row[2]),
                statements=int(row[3]),
            )
            for row in rows
        ),
    )
