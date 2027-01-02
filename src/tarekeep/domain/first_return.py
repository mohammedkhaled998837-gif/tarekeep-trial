"""How long a customer kept the first stock they took before bringing any of it back.

The turn-time report averages a type. This reads each customer's first round: the day the
first crates went out and the day the first ones came back. A customer who never brought
anything back is the one the deposit is really sitting on, and the yard finds that out from
the balance a year later rather than from the round that never closed.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.movement_records import came_back


@dataclass(frozen=True)
class FirstRound:
    """One customer's first issue and the first containers that came back."""

    party_code: str
    party_name: str
    first_issue_on: date
    first_return_on: date | None

    @property
    def days(self) -> int | None:
        """Days from the first issue to the first return, or nothing when none came."""
        if self.first_return_on is None:
            return None
        return (self.first_return_on - self.first_issue_on).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "first_issue_on": self.first_issue_on.isoformat(),
            "first_return_on": None
            if self.first_return_on is None
            else self.first_return_on.isoformat(),
            "days": self.days,
        }


def first_rounds(connection: sqlite3.Connection) -> tuple[FirstRound, ...]:
    """Every customer ever issued stock, the ones who never brought any back first.

    A reversal is not a return: it undoes an issue that was entered wrongly, and counting it
    would make a customer look like they came back the day the desk fixed a docket.
    """
    rows = connection.execute(
        f"""
        SELECT p.code, p.name,
               (SELECT MIN(m.occurred_on) FROM movements AS m
                 WHERE m.kind = 'issue' AND m.to_party_id = p.id) AS first_issue_on,
               (SELECT MIN(m.occurred_on) FROM movements AS m
                 WHERE m.from_party_id = p.id AND {came_back("m")}) AS first_return_on
        FROM parties AS p
        WHERE EXISTS (
            SELECT 1 FROM movements AS m WHERE m.kind = 'issue' AND m.to_party_id = p.id
        )
        """
    ).fetchall()
    found = [
        FirstRound(
            party_code=str(row[0]),
            party_name=str(row[1]),
            first_issue_on=date.fromisoformat(str(row[2])[:10]),
            first_return_on=None if row[3] is None else date.fromisoformat(str(row[3])[:10]),
        )
        for row in rows
    ]
    return tuple(
        sorted(found, key=lambda item: (item.days is not None, -(item.days or 0), item.party_code))
    )
