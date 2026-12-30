"""Schema version 12: statement disputes."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=12,
    name="statement_disputes",
    statements=(
        """
            CREATE TABLE statement_disputes (
                id TEXT PRIMARY KEY,
                statement_id TEXT NOT NULL REFERENCES statements (id),
                raised_on TEXT NOT NULL,
                raised_by TEXT NOT NULL REFERENCES actors (id),
                reason TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK (status IN ('open', 'upheld', 'rejected')),
                resolved_at TEXT,
                resolved_by TEXT REFERENCES actors (id),
                resolution_note TEXT,
                CHECK (status = 'open' OR resolved_at IS NOT NULL)
            )
            """,
        """
            CREATE UNIQUE INDEX statement_disputes_one_open
            ON statement_disputes (statement_id) WHERE status = 'open'
            """,
        """
            CREATE INDEX statement_disputes_by_status
            ON statement_disputes (status, raised_on)
            """,
    ),
)
