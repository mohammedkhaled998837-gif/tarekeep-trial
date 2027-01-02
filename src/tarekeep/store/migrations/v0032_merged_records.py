"""Schema version 32: a merged customer keeps what each of its records was paid and allowed."""

from tarekeep.store.migration import Migration

MIGRATION = Migration(
    version=32,
    name="merged_records",
    statements=(
        "ALTER TABLE settlements ADD COLUMN merged_from TEXT REFERENCES parties (id)",
        # Two records of one customer can both have been refunded by one run before they
        # were merged. A second refund for the same record is still a double payment.
        "DROP INDEX settlements_one_refund_per_run",
        """
            CREATE UNIQUE INDEX settlements_one_refund_per_run
            ON settlements (payout_run_id, party_id, IFNULL(merged_from, ''))
            WHERE payout_run_id IS NOT NULL
            """,
        # A merge used to move the caps of the closed record into the history of the other
        # one, which then said a cap nobody had set. The signed record knows whose it was.
        """
            UPDATE party_deposit_limits AS l SET party_id = (
                SELECT e.entity_id FROM audit_events AS e
                WHERE e.action = 'party.limit' AND e.at = l.recorded_at
                  AND e.actor_id = l.recorded_by
                  AND json_extract(e.after_json, '$.effective_from') = l.effective_from
                  AND json_extract(e.after_json, '$.deposit_limit_cents') IS l.limit_cents
                ORDER BY e.position LIMIT 1
            )
            WHERE EXISTS (
                SELECT 1 FROM audit_events AS m
                WHERE m.action = 'party.merge' AND m.entity_id = l.party_id
            )
            AND EXISTS (
                SELECT 1 FROM audit_events AS e
                WHERE e.action = 'party.limit' AND e.at = l.recorded_at
                  AND e.actor_id = l.recorded_by
                  AND json_extract(e.after_json, '$.effective_from') = l.effective_from
                  AND json_extract(e.after_json, '$.deposit_limit_cents') IS l.limit_cents
            )
            AND NOT EXISTS (
                SELECT 1 FROM audit_events AS e
                WHERE e.action = 'party.limit' AND e.at = l.recorded_at
                  AND e.entity_id = l.party_id
                  AND json_extract(e.after_json, '$.effective_from') = l.effective_from
                  AND json_extract(e.after_json, '$.deposit_limit_cents') IS l.limit_cents
            )
            """,
    ),
)
