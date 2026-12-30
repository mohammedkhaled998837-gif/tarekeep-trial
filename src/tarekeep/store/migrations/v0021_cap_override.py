"""Schema version 21: an issue may go over the cap, and says who let it.

A cap is a guard, not a law: a good customer needs stock on a Friday afternoon and the
supervisor decides to take the risk. The ledger refused that outright, so the operator
either broke the cap by hand or lost the sale. Recording the reason and the signer keeps
the guard and keeps the decision auditable.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=21,
    name="cap_override",
    statements=(
        """
            ALTER TABLE movements ADD COLUMN over_cap_note TEXT
            """,
        """
            ALTER TABLE movements ADD COLUMN over_cap_by TEXT REFERENCES actors (id)
            """,
    ),
)
