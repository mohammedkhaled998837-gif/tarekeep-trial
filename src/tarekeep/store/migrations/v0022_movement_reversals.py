"""Schema version 22: a reversal names the movement it reverses, in a column.

The reversal has always been findable by its reference - "reversal of mov-000123" - which
is a string a report has to parse and a rule has to trust. A correction that names its
original is a fact about the ledger, not a convention in a free-text field, so it gets a
column and the existing rows are filled from the convention they were written with.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=22,
    name="movement_reversals",
    statements=(
        """
            ALTER TABLE movements ADD COLUMN reverses_movement_id TEXT REFERENCES movements (id)
            """,
        # Backfill from the reference the tool has always written. Anything that does not
        # match the shape is left alone rather than guessed at.
        """
            UPDATE movements
            SET reverses_movement_id = substr(reference, 14)
            WHERE reference LIKE 'reversal of mov-%'
              AND EXISTS (
                  SELECT 1 FROM movements AS original
                  WHERE original.id = substr(movements.reference, 14)
              )
            """,
        # One reversal per movement, enforced by the database: two would put the position
        # back where the mistake left it and look like nothing happened.
        """
            CREATE UNIQUE INDEX movements_reversed_once
            ON movements (reverses_movement_id)
            WHERE reverses_movement_id IS NOT NULL
            """,
    ),
)
