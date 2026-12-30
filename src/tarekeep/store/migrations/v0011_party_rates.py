"""Schema version 11: party rates."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=11,
    name="party_rates",
    statements=(
        """
            CREATE TABLE party_rates (
                id TEXT PRIMARY KEY,
                party_id TEXT NOT NULL REFERENCES parties (id),
                container_type_id TEXT NOT NULL REFERENCES container_types (id),
                deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
                effective_from TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                recorded_by TEXT NOT NULL REFERENCES actors (id),
                note TEXT,
                UNIQUE (party_id, container_type_id, effective_from)
            )
            """,
        """
            CREATE INDEX party_rates_lookup
            ON party_rates (party_id, container_type_id, effective_from)
            """,
    ),
)
