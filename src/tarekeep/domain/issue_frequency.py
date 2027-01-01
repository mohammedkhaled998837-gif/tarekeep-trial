"""How often each customer comes to the yard.

A customer who collects weekly and one who collects twice a year can hold the same number of
crates, and the gate sees very different traffic. This reads the number of issues per customer
per month over a stretch, so a habit shows as a rhythm rather than a total.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement

MONTHS_IN_YEAR = 12


@dataclass(frozen=True)
class VisitRhythm:
    """One customer's issues spread over the months of the stretch."""

    party_code: str
    party_name: str
    issues: int
    months: int

    @property
    def per_month(self) -> float:
        """Issues per month over the stretch."""
        return self.issues / self.months if self.months else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "issues": self.issues,
            "months": self.months,
            "per_month": round(self.per_month, 2),
        }


def _months_between(since: date, until: date) -> int:
    """How many calendar months the stretch touches."""
    span = (until.year - since.year) * MONTHS_IN_YEAR + (until.month - since.month)
    return span + 1


def issue_frequency(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[VisitRhythm, ...]:
    """Every customer issued stock in the period, the most visits per month first."""
    rows = connection.execute(
        f"""
        SELECT p.code, p.name, COUNT(*)
        FROM movements AS m
        JOIN parties AS p ON p.id = m.to_party_id
        WHERE m.kind = 'issue' AND {live_movement("m", ":until")}
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY p.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    months = _months_between(since, until)
    out = [
        VisitRhythm(
            party_code=str(row[0]),
            party_name=str(row[1]),
            issues=int(row[2]),
            months=months,
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.per_month, item.party_code))
    return tuple(out)
