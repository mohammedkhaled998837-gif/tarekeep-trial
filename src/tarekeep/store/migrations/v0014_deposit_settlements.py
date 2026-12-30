"""Schema version 14: deposit settlements."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=14,
    name="deposit_settlements",
    statements=(
        """
            CREATE TABLE settlements (
                id TEXT PRIMARY KEY,
                party_id TEXT NOT NULL REFERENCES parties (id),
                kind TEXT NOT NULL CHECK (kind IN ('collected', 'refunded')),
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                occurred_on TEXT NOT NULL,
                reference TEXT,
                note TEXT,
                recorded_at TEXT NOT NULL,
                recorded_by TEXT NOT NULL REFERENCES actors (id)
            )
            """,
        """
            CREATE INDEX settlements_by_party
            ON settlements (party_id, occurred_on)
            """,
        """
            CREATE INDEX settlements_by_day
            ON settlements (occurred_on)
            """,
    ),
)
