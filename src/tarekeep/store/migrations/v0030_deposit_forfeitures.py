"""Losses and recoveries take effect on their own days at the consumed rates."""

from __future__ import annotations

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=30,
    name="deposit_forfeitures",
    statements=(
        """
        CREATE VIEW deposit_forfeitures AS
        WITH losses AS (
            SELECT m.id, m.from_party_id AS party_id, m.occurred_on,
                   SUM(h.rate_cents * c.quantity) AS amount_cents
            FROM movements AS m
            JOIN holding_consumptions AS c ON c.movement_id = m.id
            JOIN deposit_holdings AS h ON h.id = c.holding_id
            WHERE m.kind = 'loss'
            GROUP BY m.id
        )
        SELECT id, party_id, occurred_on, amount_cents FROM losses
        UNION ALL
        SELECT r.id, l.party_id, r.occurred_on, -l.amount_cents
        FROM losses AS l JOIN movements AS r ON r.reverses_movement_id = l.id
        """,
        """
        CREATE TABLE statement_closures (
            statement_id TEXT PRIMARY KEY REFERENCES statements(id),
            closed_at TEXT NOT NULL,
            closed_by TEXT NOT NULL REFERENCES actors(id),
            reason TEXT NOT NULL
        )
        """,
        # Early aged runs consumed the lots but left the same stock on the customer's
        # pooled balance. Repair only an exact match. The original movements stay intact.
        """
        WITH aged AS (
            SELECT m.from_party_id AS party_id, m.type_id, SUM(m.quantity) AS quantity
            FROM movements AS m
            WHERE m.kind = 'loss' AND EXISTS (
                SELECT 1 FROM aged_loss_runs AS a
                WHERE a.dry_run = 0 AND a.as_of = m.occurred_on
                  AND m.reference = 'aged ' || a.threshold_days || ' days'
            )
            GROUP BY m.from_party_id, m.type_id
        )
        UPDATE pool_balances AS b SET quantity = b.quantity - aged.quantity
        FROM aged
        WHERE aged.party_id = b.party_id AND aged.type_id = b.type_id
          AND b.quantity - aged.quantity = (
              SELECT COALESCE(SUM(h.quantity_outstanding), 0) FROM deposit_holdings AS h
              WHERE h.party_id = b.party_id AND h.type_id = b.type_id
          )
        """,
        "CREATE INDEX settlement_reference ON settlements(party_id, reference)",
        "CREATE INDEX movement_reference ON movements(reference, type_id, kind)",
    ),
)
