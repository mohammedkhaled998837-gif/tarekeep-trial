"""Schema version 10: reservations."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=10,
    name="reservations",
    statements=(
        """
            CREATE TABLE reservations (
                id TEXT PRIMARY KEY,
                party_id TEXT NOT NULL REFERENCES parties (id),
                type_id TEXT NOT NULL REFERENCES container_types (id),
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                pickup_on TEXT NOT NULL,
                expires_on TEXT NOT NULL CHECK (expires_on >= pickup_on),
                status TEXT NOT NULL
                    CHECK (status IN ('open', 'fulfilled', 'cancelled', 'expired')),
                note TEXT,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL REFERENCES actors (id),
                closed_at TEXT,
                closed_by TEXT REFERENCES actors (id),
                close_note TEXT,
                CHECK (status = 'open' OR closed_at IS NOT NULL)
            )
            """,
        """
            CREATE INDEX reservations_by_type
            ON reservations (type_id, status, expires_on)
            """,
        """
            CREATE INDEX reservations_by_party
            ON reservations (party_id, pickup_on)
            """,
    ),
)
