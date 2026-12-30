"""Per-prefix record numbering.

Identifiers are handed out by the database, not by the caller, so two writers
never mint the same one. The update and the read happen inside the caller's
transaction; ``RETURNING`` makes the read part of the same statement.
"""

from __future__ import annotations

import sqlite3

from tarekeep.errors import StoreError
from tarekeep.identifiers import PREFIXES, format_id


def next_identifier(connection: sqlite3.Connection, prefix: str) -> str:
    """Reserve the next sequence number for ``prefix`` and render its id."""
    if prefix not in PREFIXES:
        raise StoreError(
            "sequence prefix is not one this tool issues",
            code="store.unknown_prefix",
            prefix=prefix,
        )
    row = connection.execute(
        """
        INSERT INTO sequences (prefix, next_value) VALUES (?, 2)
        ON CONFLICT (prefix) DO UPDATE SET next_value = next_value + 1
        RETURNING next_value - 1
        """,
        (prefix,),
    ).fetchone()
    if row is None:  # pragma: no cover - RETURNING always yields on success
        raise StoreError("could not reserve a record number", code="store.sequence_failed")
    return format_id(prefix, int(row[0]))
