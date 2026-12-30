"""Schema version 20: refunds can be paid out as one run.

A payout run is how the money actually leaves: an operator reads the list, pays each
customer, and wants one thing on the record that says these refunds went out together.
Without it the ledger holds a scattering of refunds on the same afternoon and nobody can
answer "did we pay the December run?" except by adding up timestamps.
"""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=20,
    name="payout_runs",
    statements=(
        """
            CREATE TABLE payout_runs (
                id TEXT PRIMARY KEY,
                opened_on TEXT NOT NULL,
                note TEXT,
                recorded_at TEXT NOT NULL,
                recorded_by TEXT NOT NULL REFERENCES actors (id)
            )
            """,
        """
            ALTER TABLE settlements
            ADD COLUMN payout_run_id TEXT REFERENCES payout_runs (id)
            """,
        # One refund per party per run: a second row for the same party in the same run
        # is a double payment, and it would be paid out of cash the run already spent.
        """
            CREATE UNIQUE INDEX settlements_one_refund_per_run
            ON settlements (payout_run_id, party_id)
            WHERE payout_run_id IS NOT NULL
            """,
    ),
)
