"""A deposit lot belongs to a customer.

A carrier moves stock and a depot stores it; neither carries a deposit. The tool refuses to
issue to either, so a lot against one of them was written around the tool, and the statement
it feeds charges a party that never took the stock.
"""

from __future__ import annotations

from tarekeep.clock import FixedClock
from tarekeep.domain.audit_invariants import holdings_belong_to_customers
from tarekeep.domain.parties import create_party
from tarekeep.spec.enums import PartyRole
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def test_a_healthy_ledger_passes(ledger: Database) -> None:
    with ledger.transaction() as connection:
        check = holdings_belong_to_customers(connection)
    assert check.passed, check.failures


def test_a_lot_against_a_carrier_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with ledger.transaction() as connection:
        carrier = create_party(
            connection,
            clock,
            actor=supervisor,
            code="HAUL",
            name="Haulage Co",
            role=PartyRole.CARRIER,
        )
        connection.execute(
            "UPDATE deposit_holdings SET party_id = ? "
            "WHERE id = (SELECT MIN(id) FROM deposit_holdings)",
            (carrier.id,),
        )
    with ledger.transaction() as connection:
        check = holdings_belong_to_customers(connection)
    assert not check.passed
    assert any("carrier" in failure for failure in check.failures)
