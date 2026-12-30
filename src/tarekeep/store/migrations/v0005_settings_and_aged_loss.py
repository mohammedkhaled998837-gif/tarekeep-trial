"""Schema version 5: settings and aged loss."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=5,
    name="settings_and_aged_loss",
    statements=(
        """
            CREATE TABLE settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL REFERENCES actors (id)
            )
            """,
        """
            CREATE TABLE aged_loss_runs (
                id TEXT PRIMARY KEY,
                as_of TEXT NOT NULL,
                threshold_days INTEGER NOT NULL CHECK (threshold_days > 0),
                dry_run INTEGER NOT NULL CHECK (dry_run IN (0, 1)),
                holdings_touched INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                value_cents INTEGER NOT NULL,
                actor_id TEXT NOT NULL REFERENCES actors (id),
                recorded_at TEXT NOT NULL
            )
            """,
    ),
)
