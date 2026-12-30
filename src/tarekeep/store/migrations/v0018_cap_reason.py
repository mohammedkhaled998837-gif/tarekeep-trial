"""Schema version 18: a cap change says why.

A cap is a decision about a customer's credit, and the history that records it is
what an operator reads when the customer asks. The date and the amount answer half of
that question; the reason - a review, a bad month, a first order - is the half nobody
can reconstruct later.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=18,
    name="cap_reason",
    statements=(
        """
            ALTER TABLE party_deposit_limits ADD COLUMN note TEXT
            """,
    ),
)
