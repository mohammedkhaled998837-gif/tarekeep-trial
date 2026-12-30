"""Schema version 26: a record of a statement reaching the customer.

A statement that was never handed over is not a statement, it is a page. The row here says
which statement went out, how, to whom and on what day, so the depot can see at a glance
which customers are still waiting for their period's paperwork.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=26,
    name="statement_deliveries",
    statements=(
        """
            CREATE TABLE statement_deliveries (
                id TEXT PRIMARY KEY,
                statement_id TEXT NOT NULL UNIQUE REFERENCES statements (id),
                method TEXT NOT NULL CHECK (method IN ('printed', 'emailed', 'posted', 'handed')),
                recipient TEXT,
                note TEXT,
                delivered_on TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                recorded_by TEXT NOT NULL REFERENCES actors (id)
            )
            """,
        """
            CREATE INDEX statement_deliveries_by_day
            ON statement_deliveries (delivered_on)
            """,
    ),
)
