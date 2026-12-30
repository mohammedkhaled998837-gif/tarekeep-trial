"""A container in a state is held by the party that state means.

The tool decides who holds a container when it moves: a customer takes it out, a carrier
takes it on the road. A row that says a customer is carrying stock in transit was written
around the tool, and every report that reads the road would be wrong about it.
"""

from __future__ import annotations

from tarekeep.domain.audit_invariants import containers_hold_the_right_role
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def test_a_healthy_ledger_passes(ledger: Database) -> None:
    with ledger.transaction() as connection:
        check = containers_hold_the_right_role(connection)
    assert check.passed, check.failures


def test_a_customer_carrying_stock_on_the_road_is_a_finding(
    ledger: Database, supervisor: Actor
) -> None:
    with ledger.transaction() as connection:
        connection.execute(
            """
            UPDATE containers SET state = 'in_transit'
            WHERE id = (SELECT c.id FROM containers AS c
                        JOIN parties AS p ON p.id = c.holder_party_id
                        WHERE p.role = 'customer' LIMIT 1)
            """
        )
    with ledger.transaction() as connection:
        check = containers_hold_the_right_role(connection)
    assert not check.passed
    assert any("in_transit" in failure for failure in check.failures)
