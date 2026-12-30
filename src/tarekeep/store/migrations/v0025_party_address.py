"""Schema version 25: the address a delivery goes to.

A depot that cannot say where a customer's shop is keeps the address on a docket or in a
phone. One nullable column puts it where the statement and the chase list can print it.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=25,
    name="party_address",
    statements=("ALTER TABLE parties ADD COLUMN address TEXT",),
)
