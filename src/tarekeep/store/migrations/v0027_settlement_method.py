"""Schema version 27: how the deposit money moved.

A receipt that says 500 was collected says nothing about whether the counter took cash, a
cheque or a transfer. One nullable column keeps that, so a day's takings can be read by the
way the money actually arrived instead of as one undivided total.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=27,
    name="settlement_method",
    statements=("ALTER TABLE settlements ADD COLUMN method TEXT",),
)
