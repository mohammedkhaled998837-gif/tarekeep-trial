"""Schema version 17: a deposit cap is a value over time, not a column.

``parties.deposit_limit_cents`` says what the cap is now, which answers today and
answers a closed month wrongly: raising a cap in December must not make a November
issue look refused for no reason. The history table is the same shape the deposit
rates already use - a value and the day it applies from - and the column stays as
the fast read of the newest one.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=17,
    name="party_deposit_limits",
    statements=(
        """
            CREATE TABLE party_deposit_limits (
                id TEXT PRIMARY KEY,
                party_id TEXT NOT NULL REFERENCES parties (id),
                limit_cents INTEGER CHECK (limit_cents IS NULL OR limit_cents >= 0),
                effective_from TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                recorded_by TEXT NOT NULL REFERENCES actors (id)
            )
            """,
        # The cap in force on a day is the newest row on or before it, so the read is
        # an index walk backwards rather than a scan of every change a party ever had.
        """
            CREATE INDEX party_deposit_limits_by_party
            ON party_deposit_limits (party_id, effective_from DESC, recorded_at DESC)
            """,
        # Backfill: every party that already carries a cap gets one row, dated the day
        # the party was created, so a report about the past reads the cap it had rather
        # than no cap at all. The identifier is taken from the party so the migration is
        # deterministic, and the sequence is seeded past the highest one it wrote.
        """
            INSERT INTO party_deposit_limits
                (id, party_id, limit_cents, effective_from, recorded_at, recorded_by)
            SELECT 'pdl-' || substr(p.id, 5), p.id, p.deposit_limit_cents,
                   substr(p.created_at, 1, 10), p.created_at, p.created_by
            FROM parties AS p
            WHERE p.deposit_limit_cents IS NOT NULL
            """,
        """
            INSERT INTO sequences (prefix, next_value)
            SELECT 'pdl', COALESCE(MAX(CAST(substr(id, 5) AS INTEGER)), 0) + 1
            FROM party_deposit_limits
            WHERE NOT EXISTS (SELECT 1 FROM sequences WHERE prefix = 'pdl')
            GROUP BY 1
            HAVING count(*) > 0
            """,
        """
            UPDATE sequences
            SET next_value = MAX(next_value, (
                SELECT COALESCE(MAX(CAST(substr(id, 5) AS INTEGER)), 0) + 1
                FROM party_deposit_limits
            ))
            WHERE prefix = 'pdl'
            """,
    ),
)
