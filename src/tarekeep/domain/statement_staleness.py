"""Whether an issued statement still describes the period it covers.

A statement is a snapshot: it says what the ledger said when it was generated.
A movement recorded afterwards but dated inside that period is the case a
customer rings about, so the question "is this still current" is answered here
and named with the count and the date.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tarekeep.errors import NotFoundError


@dataclass(frozen=True)
class Staleness:
    """Whether a statement still describes its period."""

    statement_id: str
    movements_after: int
    latest: str | None

    @property
    def stale(self) -> bool:
        """A statement is stale when a movement landed in its period after it."""
        return self.movements_after > 0


def staleness(connection: sqlite3.Connection, statement_id: str) -> Staleness:
    """Count the movements dated in a statement's period but recorded after it.

    This is the question a customer asks when the numbers do not add up: the
    statement says one thing, the ledger says another, and the difference is a
    movement that arrived late. Naming the count and the date makes the answer a
    supersede rather than an argument.
    """
    row = connection.execute(
        """
        SELECT s.id AS id, COUNT(m.id) AS movements, MAX(m.recorded_at) AS latest
        FROM statements AS s
        LEFT JOIN movements AS m
          ON m.occurred_on BETWEEN s.period_start AND s.period_end
         AND m.recorded_at > s.generated_at
         AND (m.from_party_id = s.party_id OR m.to_party_id = s.party_id)
        WHERE s.id = ?
        GROUP BY s.id
        """,
        (statement_id.strip(),),
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"no statement matches {statement_id!r}",
            code="statement.unknown",
            statement=statement_id,
        )
    return Staleness(
        statement_id=str(row["id"]),
        movements_after=int(row["movements"]),
        latest=None if row["latest"] is None else str(row["latest"]),
    )


def stale_statements(connection: sqlite3.Connection) -> list[Staleness]:
    """Every issued statement that no longer describes its period, oldest first.

    A late movement makes one statement stale; a reopened month can make several.
    Asking the whole book once is how the operator finds them before a customer
    does.
    """
    rows = connection.execute(
        """
        SELECT s.id AS id, COUNT(m.id) AS movements, MAX(m.recorded_at) AS latest
        FROM statements AS s
        LEFT JOIN movements AS m
          ON m.occurred_on BETWEEN s.period_start AND s.period_end
         AND m.recorded_at > s.generated_at
         AND (m.from_party_id = s.party_id OR m.to_party_id = s.party_id)
        WHERE s.status = 'issued'
        GROUP BY s.id
        HAVING COUNT(m.id) > 0
        ORDER BY s.period_start, s.id
        """
    ).fetchall()
    return [
        Staleness(
            statement_id=str(row["id"]),
            movements_after=int(row["movements"]),
            latest=None if row["latest"] is None else str(row["latest"]),
        )
        for row in rows
    ]
