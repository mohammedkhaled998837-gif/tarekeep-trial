"""Schema version 15: the day a lot entered the party's hands."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=15,
    name="lot_acquisition",
    statements=(
        """
        ALTER TABLE deposit_holdings ADD COLUMN acquired_on TEXT
        """,
        """
        UPDATE deposit_holdings SET acquired_on = issued_on
        """,
        """
        CREATE INDEX holdings_by_acquisition
        ON deposit_holdings (party_id, acquired_on)
        """,
    ),
)
