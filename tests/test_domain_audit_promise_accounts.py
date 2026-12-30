"""A promise standing belongs to an account the desk can still trade with.

The tool refuses to switch an account off, or retire a type, while a promise stands on it.
A promise left open against either was written around that refusal, and it holds capacity
for a pickup nobody is allowed to record.
"""

from __future__ import annotations

from datetime import date

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.audit_record_invariants import promises_are_for_trading_accounts
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party
from tarekeep.domain.reservations import create_reservation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def _promise(database: Database, clock: FixedClock, supervisor: Actor) -> str:
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=date(2026, 1, 1),
        )
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="GOOD",
            name="Good Bakery",
            role=PartyRole.CUSTOMER,
        )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 2),
            quantity=20,
        )
        return create_reservation(
            connection,
            clock,
            actor=supervisor,
            party_reference="GOOD",
            type_reference="CRATE",
            quantity=4,
            pickup_on=date(2027, 1, 10),
            expires_on=None,
        ).id


def test_a_promise_on_a_trading_account_passes(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _promise(database, clock, supervisor)
    with database.transaction() as connection:
        check = promises_are_for_trading_accounts(connection)
    assert check.passed, check.failures


def test_a_promise_on_a_closed_account_is_a_finding(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _promise(database, clock, supervisor)
    with database.transaction() as connection:
        connection.execute("UPDATE parties SET active = 0")
    with database.transaction() as connection:
        check = promises_are_for_trading_accounts(connection)
    assert not check.passed
    assert any("GOOD" in failure for failure in check.failures)
