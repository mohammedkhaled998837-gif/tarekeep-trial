"""Movements: deposit caps, the overrides and the corrections."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.holding_queries import exposure_cents
from tarekeep.domain.parties import create_party, set_deposit_limit
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database
from tests.conftest import World

JANUARY = date(2026, 1, 1)
MARCH = date(2026, 3, 1)


@pytest.fixture
def world(database: Database, clock: FixedClock, supervisor: Actor) -> World:
    with database.transaction() as connection:
        keg = create_type(
            connection,
            clock,
            actor=supervisor,
            code="KEG50",
            name="Fifty litre keg",
            tracking=Tracking.SERIAL,
            deposit_cents=3000,
            effective_from=JANUARY,
        )
        crate = create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        acme = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        beta = create_party(
            connection, clock, actor=supervisor, code="BETA", name="Beta", role=PartyRole.CUSTOMER
        )
        carrier = create_party(
            connection, clock, actor=supervisor, code="HAUL", name="Haul", role=PartyRole.CARRIER
        )
        for serial in ("K-1", "K-2", "K-3"):
            register(
                connection,
                clock,
                actor=supervisor,
                serial=serial,
                type_reference="KEG50",
                acquired_on=JANUARY,
            )
        # Pooled stock: the operator holds 100 crates on site.
        connection.execute(
            "INSERT INTO pool_balances (type_id, party_id, quantity) VALUES (?, NULL, 100)",
            (crate.id,),
        )
    return World(keg=keg, crate=crate, acme=acme, beta=beta, carrier=carrier)


def test_an_issue_beyond_a_party_deposit_limit_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:

    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=5000,
            effective_from=JANUARY,
        )
        with pytest.raises(RuleViolation) as caught:
            movements.issue(
                connection,
                clock,
                actor=supervisor,
                type_reference="KEG50",
                party_reference="ACME",
                occurred_on=JANUARY,
                serials=("K-1", "K-2"),
            )
    assert caught.value.code == "party.limit_exceeded"
    assert caught.value.details["limit_cents"] == 5000
    assert caught.value.details["requested_cents"] == 6000


def test_an_issue_within_the_limit_goes_through(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:

    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=6000,
            effective_from=JANUARY,
        )
        movement = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "K-2"),
        )
    assert movement.quantity == 2


def test_a_transfer_that_would_break_the_receiver_cap_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    """The deposit goes with the containers, so the cap has to be asked here too."""
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "K-2"),
        )
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="BETA",
            limit_cents=3000,
            effective_from=JANUARY,
        )
        with pytest.raises(RuleViolation) as caught:
            movements.hand_over(
                connection,
                clock,
                actor=supervisor,
                type_reference="KEG50",
                from_reference="ACME",
                to_reference="BETA",
                occurred_on=date(2026, 2, 1),
                serials=("K-1", "K-2"),
            )
    assert caught.value.code == "party.limit_exceeded"
    assert caught.value.details["party"] == "BETA"


def test_a_transfer_within_the_receiver_cap_goes_through(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "K-2"),
        )
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="BETA",
            limit_cents=9000,
            effective_from=JANUARY,
        )
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            from_reference="ACME",
            to_reference="BETA",
            occurred_on=date(2026, 2, 1),
            serials=("K-1", "K-2"),
        )

    assert exposure_cents(database.connection, party_id=world.beta.id) == 6000


def test_an_issue_over_the_cap_is_refused_without_a_reason(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=3000,
            effective_from=JANUARY,
        )
        with pytest.raises(RuleViolation) as caught:
            movements.issue(
                connection,
                clock,
                actor=supervisor,
                type_reference="KEG50",
                party_reference="ACME",
                occurred_on=JANUARY,
                serials=("K-1", "K-2"),
            )
    assert caught.value.code == "party.limit_exceeded"


def test_an_issue_over_the_cap_goes_through_with_a_reason(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    """A cap is a guard, not a law: the supervisor may take the risk, on the record."""
    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=3000,
            effective_from=JANUARY,
        )
        movement = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "K-2"),
            over_cap="Friday delivery, owner approved",
        )

    row = database.connection.execute(
        "SELECT over_cap_note, over_cap_by FROM movements WHERE id = ?", (movement.id,)
    ).fetchone()
    assert row["over_cap_note"] == "Friday delivery, owner approved"
    assert row["over_cap_by"] == supervisor.id


def test_an_issue_over_the_cap_is_refused_to_a_role_that_cannot_change_terms(
    database: Database, clock: FixedClock, supervisor: Actor, world: World, auditor: Actor
) -> None:
    """The override needs the capability that can change a customer's terms, not just a docket."""
    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=3000,
            effective_from=JANUARY,
        )
        with pytest.raises(RuleViolation) as caught:
            movements.issue(
                connection,
                clock,
                actor=auditor,
                type_reference="KEG50",
                party_reference="ACME",
                occurred_on=JANUARY,
                serials=("K-1", "K-2"),
                over_cap="trying it on",
            )
    assert caught.value.code in {"actor.not_permitted", "party.limit_exceeded"}


def test_a_transfer_over_the_receiver_cap_goes_through_with_a_reason(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    """The same guard, the same escape: a hand-over can be let past a cap on the record."""
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "K-2"),
        )
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="BETA",
            limit_cents=3000,
            effective_from=JANUARY,
        )
        movement = movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            from_reference="ACME",
            to_reference="BETA",
            occurred_on=date(2026, 2, 1),
            serials=("K-1", "K-2"),
            over_cap="carrier pickup, owner approved",
        )

    row = database.connection.execute(
        "SELECT over_cap_note, over_cap_by FROM movements WHERE id = ?", (movement.id,)
    ).fetchone()
    assert row["over_cap_note"] == "carrier pickup, owner approved"
    assert row["over_cap_by"] == supervisor.id
    assert exposure_cents(database.connection, party_id=world.beta.id) == 6000


def test_a_transfer_over_the_cap_still_refuses_without_a_reason(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "K-2"),
        )
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="BETA",
            limit_cents=3000,
            effective_from=JANUARY,
        )
        with pytest.raises(RuleViolation) as caught:
            movements.hand_over(
                connection,
                clock,
                actor=supervisor,
                type_reference="KEG50",
                from_reference="ACME",
                to_reference="BETA",
                occurred_on=date(2026, 2, 1),
                serials=("K-1", "K-2"),
            )
    assert caught.value.code == "party.limit_exceeded"
