"""Schema version 16: a settlement can be reversed."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=16,
    name="settlement_reversal",
    statements=(
        """
            ALTER TABLE settlements
            ADD COLUMN reverses_settlement_id TEXT REFERENCES settlements (id)
            """,
        # One correction per settlement, enforced by the database rather than by a
        # read-then-write in the domain: two reversals of the same receipt would put
        # the cash position back to where it started and look like nothing happened.
        """
            CREATE UNIQUE INDEX settlements_reversed_once
            ON settlements (reverses_settlement_id)
            WHERE reverses_settlement_id IS NOT NULL
            """,
    ),
)
