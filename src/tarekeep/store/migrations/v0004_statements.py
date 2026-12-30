"""Schema version 4: statements."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=4,
    name="statements",
    statements=(
        """
            CREATE TABLE statements (
                id TEXT PRIMARY KEY,
                party_id TEXT NOT NULL REFERENCES parties (id),
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL,
                status TEXT NOT NULL,
                opening_value_cents INTEGER NOT NULL,
                issued_value_cents INTEGER NOT NULL,
                refunded_value_cents INTEGER NOT NULL,
                forfeited_value_cents INTEGER NOT NULL,
                closing_value_cents INTEGER NOT NULL,
                generated_at TEXT NOT NULL,
                generated_by TEXT NOT NULL REFERENCES actors (id),
                superseded_by TEXT REFERENCES statements (id),
                CHECK (period_end >= period_start)
            )
            """,
        """
            CREATE INDEX statements_by_party_period
            ON statements (party_id, period_start, period_end)
            """,
        """
            CREATE TABLE statement_lines (
                statement_id TEXT NOT NULL REFERENCES statements (id),
                position INTEGER NOT NULL,
                movement_id TEXT NOT NULL REFERENCES movements (id),
                occurred_on TEXT NOT NULL,
                kind TEXT NOT NULL,
                type_id TEXT NOT NULL REFERENCES container_types (id),
                quantity INTEGER NOT NULL,
                value_cents INTEGER NOT NULL,
                PRIMARY KEY (statement_id, position)
            )
            """,
    ),
)
