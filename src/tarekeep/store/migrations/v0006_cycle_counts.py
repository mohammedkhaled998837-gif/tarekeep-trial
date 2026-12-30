"""Schema version 6: cycle counts."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=6,
    name="cycle_counts",
    statements=(
        """
            CREATE TABLE count_sessions (
                id TEXT PRIMARY KEY,
                location_party_id TEXT REFERENCES parties (id),
                status TEXT NOT NULL,
                opened_at TEXT NOT NULL,
                opened_by TEXT NOT NULL REFERENCES actors (id),
                closed_at TEXT,
                closed_by TEXT REFERENCES actors (id),
                posted_at TEXT,
                posted_by TEXT REFERENCES actors (id)
            )
            """,
        """
            CREATE TABLE count_lines (
                session_id TEXT NOT NULL REFERENCES count_sessions (id),
                position INTEGER NOT NULL,
                type_id TEXT NOT NULL REFERENCES container_types (id),
                expected_quantity INTEGER NOT NULL CHECK (expected_quantity >= 0),
                counted_quantity INTEGER,
                variance_quantity INTEGER,
                PRIMARY KEY (session_id, position)
            )
            """,
        """
            CREATE UNIQUE INDEX count_lines_one_per_type
            ON count_lines (session_id, type_id)
            """,
        """
            CREATE UNIQUE INDEX count_sessions_one_open_per_location
            ON count_sessions (IFNULL(location_party_id, ''))
            WHERE status IN ('open', 'closed')
            """,
    ),
)
