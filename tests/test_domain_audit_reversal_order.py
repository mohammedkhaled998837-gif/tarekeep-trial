"""A correction is dated on or after what it corrects.

A reversal that runs backwards is read backwards by every report that puts the pair in date
order: the ledger shows the fix before the mistake. The tool refuses to write one, so a row
that does it was written around the refusal.
"""

from __future__ import annotations

from tarekeep.domain.audit_record_invariants import reversals_follow_what_they_correct
from tarekeep.store import Database


def test_a_healthy_ledger_passes(ledger: Database) -> None:
    with ledger.transaction() as connection:
        check = reversals_follow_what_they_correct(connection)
    assert check.passed, check.failures


def test_a_reversal_dated_before_its_original_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        original = connection.execute(
            "SELECT id, occurred_on FROM movements WHERE kind = 'issue' LIMIT 1"
        ).fetchone()
        connection.execute(
            """
            INSERT INTO movements
                (id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
                 reference, note, actor_id, recorded_at, adjust_delta, over_cap_note,
                 over_cap_by, reverses_movement_id)
            SELECT 'mov-bad', kind, type_id, quantity, to_party_id, from_party_id,
                   date(occurred_on, '-10 day'), 'reversal of ' || id, note, actor_id,
                   recorded_at, adjust_delta, over_cap_note, over_cap_by, id
            FROM movements WHERE id = ?
            """,
            (original["id"],),
        )
    with ledger.transaction() as connection:
        check = reversals_follow_what_they_correct(connection)
    assert not check.passed
    assert any("mov-bad" in failure for failure in check.failures)
