"""Schema version 13: dispute correction."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=13,
    name="dispute_correction",
    statements=(
        """
            ALTER TABLE statement_disputes
            ADD COLUMN corrected_by TEXT REFERENCES statements (id)
            """,
    ),
)
