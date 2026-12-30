"""A type with a promise standing cannot be retired.

The promise is a promise of that type: the customer is coming for crates the yard has said
it will keep. Retiring the type first leaves a pickup that cannot be recorded and a
customer who was told the stock was theirs.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.container_types import create_type, retire_type
from tarekeep.domain.parties import create_party
from tarekeep.domain.reservations import create_reservation
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def test_a_type_with_a_promise_cannot_be_retired(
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
            retire_type(connection, clock, actor=supervisor, reference="CRATE", active=False)
    assert refused.value.code == "type.still_promised"
