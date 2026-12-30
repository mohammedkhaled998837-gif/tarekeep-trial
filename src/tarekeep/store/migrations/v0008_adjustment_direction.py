"""Schema version 8: adjustment direction."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=8,
    name="adjustment_direction",
    statements=(
        """
            ALTER TABLE movements ADD COLUMN adjust_delta INTEGER
                CHECK (adjust_delta IS NULL OR adjust_delta != 0)
            """,
    ),
)
