"""Schema version 23: a party carries the phone and the email the depot calls.

A depot chases a customer about an overdue deposit, and the number it rings is not in
the ledger: it lives on a whiteboard or in somebody's phone. Two nullable columns cost
nothing and answer the one question a report cannot - who do we ring about this money.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=23,
    name="party_contact",
    statements=(
        "ALTER TABLE parties ADD COLUMN phone TEXT",
        "ALTER TABLE parties ADD COLUMN email TEXT",
    ),
)
