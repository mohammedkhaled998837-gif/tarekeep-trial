"""Schema version 28: a note on a container type.

"CRATE" is not enough on its own: a depot carries the red 20-litre crates and the blue
ones that stack the other way, and the difference lives in somebody's head. One nullable
column puts it on the type, where the person issuing stock can read it.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=28,
    name="type_note",
    statements=("ALTER TABLE container_types ADD COLUMN note TEXT",),
)
