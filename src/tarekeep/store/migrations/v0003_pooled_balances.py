"""Schema version 3: pooled balances."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=3,
    name="pooled_balances",
    statements=(
        """
            CREATE TABLE pool_balances (
                type_id TEXT NOT NULL REFERENCES container_types (id),
                party_id TEXT REFERENCES parties (id),
                quantity INTEGER NOT NULL CHECK (quantity >= 0)
            )
            """,
        """
            CREATE UNIQUE INDEX pool_balances_location
            ON pool_balances (type_id, IFNULL(party_id, ''))
            """,
    ),
)
