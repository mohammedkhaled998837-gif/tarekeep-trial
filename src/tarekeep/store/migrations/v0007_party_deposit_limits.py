"""Schema version 7: party deposit limits."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=7,
    name="party_deposit_limits",
    statements=(
        """
            ALTER TABLE parties ADD COLUMN deposit_limit_cents INTEGER
                CHECK (deposit_limit_cents IS NULL OR deposit_limit_cents >= 0)
            """,
    ),
)
