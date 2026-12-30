"""Schema version 24: a container carries the note the yard wrote on it.

Serials are stamped on metal and sometimes hard to read; a dent, a repaint or a replaced
lid is the kind of thing the person holding it knows and the ledger does not. One nullable
column, so the note travels with the container instead of a whiteboard in the yard.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=24,
    name="container_note",
    statements=("ALTER TABLE containers ADD COLUMN note TEXT",),
)
