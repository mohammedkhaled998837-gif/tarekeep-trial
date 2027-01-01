"""How often a customer's deposit cap is let past.

A cap that is overridden every other issue is not a cap. This reads the overrides against the
issues for each customer, so a policy that exists on paper and not at the counter shows up as
the rate it really is.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement

PERCENT = 100.0


@dataclass(frozen=True)
class OverrideRate:
    """One customer's issues and how many went past their cap."""

    party_code: str
    party_name: str
    issues: int
    overrides: int

    @property
    def percent(self) -> float:
        """The part of the issues that went past the cap."""
        return self.overrides * PERCENT / self.issues if self.issues else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "issues": self.issues,
            "overrides": self.overrides,
            "percent": round(self.percent, 1),
        }


def override_rates(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[OverrideRate, ...]:
    """Every customer issued stock in the period, the highest override rate first."""
    rows = connection.execute(
        f"""
        SELECT p.code, p.name, COUNT(*),
               COALESCE(SUM(CASE WHEN m.over_cap_note IS NOT NULL THEN 1 ELSE 0 END), 0)
        FROM movements AS m
        JOIN parties AS p ON p.id = m.to_party_id
        WHERE m.kind = 'issue' AND {live_movement("m", ":until")}
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY p.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        OverrideRate(
            party_code=str(row[0]),
            party_name=str(row[1]),
            issues=int(row[2]),
            overrides=int(row[3]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.percent, item.party_code))
    return tuple(out)
