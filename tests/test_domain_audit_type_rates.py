"""A container type carries a deposit price.

The price is what an issue opens the lot at. A type with no rate on file prices its stock at
nothing: the crates go out and the deposit the customer owes is zero, and the statement that
follows is right about a number that should never have been nil.
"""

from __future__ import annotations

from tarekeep.domain.audit_record_invariants import every_type_carries_a_rate
from tarekeep.store import Database


def test_a_healthy_ledger_passes(ledger: Database) -> None:
    with ledger.transaction() as connection:
        check = every_type_carries_a_rate(connection)
    assert check.passed, check.failures


def test_a_type_with_no_price_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute(
            "DELETE FROM deposit_rates WHERE container_type_id = "
            "(SELECT id FROM container_types WHERE code = 'CRATE')"
        )
    with ledger.transaction() as connection:
        check = every_type_carries_a_rate(connection)
    assert not check.passed
    assert any("CRATE" in failure for failure in check.failures)
