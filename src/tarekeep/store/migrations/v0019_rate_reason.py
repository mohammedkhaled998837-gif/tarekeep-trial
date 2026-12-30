"""Schema version 19: a deposit rate says why it moved.

The rate history is append-only and priced into every lot, so the number is already
recorded twice. What it cannot say is why: a supplier's cost, a board decision, a
correction of a typo. A price change nobody can explain is the first thing an auditor
asks about, and the answer was living in someone's inbox.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=19,
    name="rate_reason",
    statements=(
        """
            ALTER TABLE deposit_rates ADD COLUMN note TEXT
            """,
    ),
)
