"""The cap is written twice, so the two copies are checked against each other.

``parties.deposit_limit_cents`` is what the party page and the customer list read today, and
``party_deposit_limits`` is what every report about a past day reads. The tool keeps them in
step on purpose; a row written around the tool leaves the two answers disagreeing about the
same customer, and whichever one is read first decides what the counter says.
"""

from __future__ import annotations

import sqlite3

from tarekeep.domain.audit_invariants import Check
from tarekeep.money import format_cents


def cap_column_matches_the_history(connection: sqlite3.Connection) -> Check:
    """The cap on the party row is the cap the history says is in force."""
    rows = connection.execute(
        """
        SELECT p.code AS code, p.deposit_limit_cents AS column_cents,
               (
                   SELECT l.limit_cents FROM party_deposit_limits AS l
                   WHERE l.party_id = p.id
                     AND l.effective_from = (
                         SELECT MAX(x.effective_from) FROM party_deposit_limits AS x
                         WHERE x.party_id = p.id
                     )
                   ORDER BY l.recorded_at DESC, l.id DESC LIMIT 1
               ) AS newest_cents,
               (
                   SELECT COUNT(*) FROM party_deposit_limits AS l WHERE l.party_id = p.id
               ) AS history_rows
        FROM parties AS p
        WHERE p.deposit_limit_cents IS NOT NULL
           OR EXISTS (SELECT 1 FROM party_deposit_limits AS l WHERE l.party_id = p.id)
        ORDER BY p.code
        """
    ).fetchall()
    failures = tuple(
        f"{row['code']}: party row says {_limit(row['column_cents'])}, "
        f"history says {_limit(row['newest_cents'])}"
        for row in rows
        if row["column_cents"] != row["newest_cents"]
    )
    return Check(
        name="cap_column_matches_the_history",
        description="the cap on the party row matches the newest row of its history",
        passed=not failures,
        checked=len(rows),
        failures=failures,
    )


def _limit(value: int | None) -> str:
    return "none" if value is None else format_cents(value)
