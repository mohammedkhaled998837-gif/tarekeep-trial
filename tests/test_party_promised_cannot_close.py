"""An account with a promise standing cannot be switched off.

The promise holds capacity against stock it means to collect. Switching the account off
leaves a pickup nobody is allowed to make, and the stock stays promised to a customer the
desk can no longer trade with.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party, set_active
from tarekeep.domain.reservations import create_reservation
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

MARCH = date(2026, 3, 1)


def test_a_customer_with_a_promise_cannot_be_deactivated(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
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
        create_reservation(
            connection,
            clock,
            actor=supervisor,
            party_reference="GOOD",
            type_reference="CRATE",
            quantity=4,
            pickup_on=date(2027, 1, 10),
            expires_on=None,
        )
        with pytest.raises(RuleViolation) as refused:
            set_active(connection, clock, actor=supervisor, reference="GOOD", active=False)
    assert refused.value.code == "party.still_promised"
