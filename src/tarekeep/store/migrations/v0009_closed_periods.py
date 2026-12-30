"""Schema version 9: closed periods."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=9,
    name="closed_periods",
    statements=(
        """
            CREATE TABLE closed_periods (
                id TEXT PRIMARY KEY,
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL CHECK (period_end >= period_start),
                closed_at TEXT NOT NULL,
                closed_by TEXT NOT NULL REFERENCES actors (id),
                note TEXT,
                reopened_at TEXT,
                reopened_by TEXT REFERENCES actors (id),
                reopen_reason TEXT
            )
            """,
        "CREATE INDEX closed_periods_by_range ON closed_periods (period_start, period_end)",
    ),
)
