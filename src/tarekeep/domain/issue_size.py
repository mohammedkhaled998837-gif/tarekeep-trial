"""How big a handful each customer takes at a time.

Two customers can take the same crates in a month, one in four trips and one in a single run,
and the yard feels the difference at the gate. This reads the size of each customer's issues
over a period rather than the total they came to.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement


@dataclass(frozen=True)
class IssueSize:
    """One customer's issues and how big they were."""

    party_code: str
    party_name: str
    issues: int
    quantity: int

    @property
    def average(self) -> float:
        """Containers per issue on average."""
        return self.quantity / self.issues if self.issues else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "issues": self.issues,
            "quantity": self.quantity,
            "average": round(self.average, 1),
        }


def issue_sizes(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[IssueSize, ...]:
    """Every customer issued stock in the period, the biggest handful first."""
    rows = connection.execute(
        f"""
        SELECT p.code, p.name, COUNT(*), COALESCE(SUM(m.quantity), 0)
        FROM movements AS m
        JOIN parties AS p ON p.id = m.to_party_id
        WHERE m.kind = 'issue' AND {live_movement("m", ":until")}
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY p.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        IssueSize(
            party_code=str(row[0]),
            party_name=str(row[1]),
            issues=int(row[2]),
            quantity=int(row[3]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.average, item.party_code))
    return tuple(out)
