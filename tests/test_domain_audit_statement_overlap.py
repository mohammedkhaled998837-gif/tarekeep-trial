"""Two live statements over the same days charge the same deposit twice.

The tool refuses an overlap when it issues a statement, so a pair here was written around
it, and the customer is holding two pages that both claim the closing balance.
"""

from __future__ import annotations

from datetime import date

from tarekeep.clock import FixedClock
from tarekeep.domain.audit_record_invariants import statements_do_not_cover_the_same_days
from tarekeep.domain.statements import generate
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def test_a_healthy_ledger_passes(ledger: Database) -> None:
    with ledger.transaction() as connection:
        check = statements_do_not_cover_the_same_days(connection)
    assert check.passed, check.failures


def test_two_live_pages_over_the_same_days_are_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with ledger.transaction() as connection:
        generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
        )
        connection.execute(
            """
            INSERT INTO statements
                (id, party_id, period_start, period_end, status, opening_value_cents,
                 issued_value_cents, refunded_value_cents, forfeited_value_cents,
                 closing_value_cents, generated_at, generated_by, superseded_by)
            SELECT 'stmt-dup', party_id, '2026-01-15', '2026-02-15', status, opening_value_cents,
                   issued_value_cents, refunded_value_cents, forfeited_value_cents,
                   closing_value_cents, generated_at, generated_by, NULL
            FROM statements WHERE party_id = (SELECT id FROM parties WHERE code = 'ACME')
            LIMIT 1
            """
        )
    with ledger.transaction() as connection:
        check = statements_do_not_cover_the_same_days(connection)
    assert not check.passed
    assert any("stmt-dup" in failure for failure in check.failures)
