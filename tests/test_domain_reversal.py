"""Reversing a movement: what it undoes, and what it refuses to undo."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movement_reversal, movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register, require_container
from tarekeep.domain.holding_queries import exposure_cents, open_holdings
from tarekeep.domain.parties import create_party
from tarekeep.domain.pool_balances import balance_at
from tarekeep.errors import NotFoundError, RuleViolation
from tarekeep.spec.enums import ContainerState, PartyRole, Tracking
from tarekeep.spec.models import Actor, ContainerType, Party
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
FEBRUARY = date(2026, 2, 1)


@pytest.fixture
def world(database: Database, clock: FixedClock, supervisor: Actor) -> tuple[ContainerType, Party]:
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
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        customer = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        for serial in ("K-1", "K-2"):
            register(
                connection,
                clock,
                actor=supervisor,
                serial=serial,
                type_reference="KEG50",
                acquired_on=JANUARY,
            )
        connection.execute(
            "INSERT INTO pool_balances (type_id, party_id, quantity) "
            "SELECT id, NULL, 40 FROM container_types WHERE code = 'CRATE'"
        )
    return keg, customer


def test_reversing_an_issue_takes_the_container_back(
    database: Database, clock: FixedClock, supervisor: Actor, world: tuple[ContainerType, Party]
) -> None:
    _, customer = world
    with database.transaction() as connection:
        issued = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        reversal = movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id=issued.id,
            reason="docket belonged to the other depot",
        )
    assert reversal.kind.value == "return"
    assert reversal.reference == f"reversal of {issued.id}"
    assert reversal.note == "docket belonged to the other depot"
    assert exposure_cents(database.connection, party_id=customer.id) == 0
    container = require_container(database.connection, "K-1")
    assert container.state is ContainerState.AVAILABLE
    assert container.holder_party_id is None


def test_reversing_a_return_puts_the_lot_back(
    database: Database, clock: FixedClock, supervisor: Actor, world: tuple[ContainerType, Party]
) -> None:
    _, customer = world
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
        returned = movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=FEBRUARY,
            serials=("K-1",),
        )
        reversal = movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id=returned.id,
            reason="the keg was never unloaded",
        )
    assert reversal.kind.value == "issue"
    lots = open_holdings(database.connection, party_id=customer.id)
    assert sum(lot.quantity_outstanding for lot in lots) == 2
    assert exposure_cents(database.connection, party_id=customer.id) == 6000
    container = require_container(database.connection, "K-1")
    assert container.state is ContainerState.ISSUED
    assert container.holder_party_id == customer.id


def test_reversing_a_pooled_issue_moves_the_balance_back(
    database: Database, clock: FixedClock, supervisor: Actor, world: tuple[ContainerType, Party]
) -> None:
    _, customer = world
    with database.transaction() as connection:
        crate_id = connection.execute(
            "SELECT id FROM container_types WHERE code = 'CRATE'"
        ).fetchone()[0]
        issued = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=10,
        )
        movement_reversal.reverse(
            connection, clock, actor=supervisor, movement_id=issued.id, reason="counted twice"
        )
    assert balance_at(database.connection, type_id=str(crate_id), party_id=None) == 40
    assert balance_at(database.connection, type_id=str(crate_id), party_id=customer.id) == 0
    assert exposure_cents(database.connection, party_id=customer.id) == 0


def test_a_reversal_cannot_be_reversed_twice(
    database: Database, clock: FixedClock, supervisor: Actor, world: tuple[ContainerType, Party]
) -> None:
    with database.transaction() as connection:
        issued = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        movement_reversal.reverse(
            connection, clock, actor=supervisor, movement_id=issued.id, reason="wrong depot"
        )
        with pytest.raises(RuleViolation) as caught:
            movement_reversal.reverse(
                connection, clock, actor=supervisor, movement_id=issued.id, reason="again"
            )
    assert caught.value.code == "movement.already_reversed"


def test_a_partly_returned_issue_cannot_be_reversed(
    database: Database, clock: FixedClock, supervisor: Actor, world: tuple[ContainerType, Party]
) -> None:
    with database.transaction() as connection:
        issued = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "K-2"),
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=FEBRUARY,
            serials=("K-1",),
        )
        with pytest.raises(RuleViolation) as caught:
            movement_reversal.reverse(
                connection, clock, actor=supervisor, movement_id=issued.id, reason="wrong"
            )
    assert caught.value.code == "movement.reversal_conflict"
    assert caught.value.details["outstanding"] == 1


def test_a_movement_that_is_not_an_issue_or_return_is_not_reversible(
    database: Database, clock: FixedClock, supervisor: Actor, world: tuple[ContainerType, Party]
) -> None:
    with database.transaction() as connection:
        intake = movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=JANUARY,
            quantity=5,
        )
        with pytest.raises(RuleViolation) as caught:
            movement_reversal.reverse(
                connection, clock, actor=supervisor, movement_id=intake.id, reason="mistake"
            )
    assert caught.value.code == "movement.not_reversible"


def test_a_reversal_needs_a_reason(
    database: Database, clock: FixedClock, supervisor: Actor, world: tuple[ContainerType, Party]
) -> None:
    with database.transaction() as connection:
        issued = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        with pytest.raises(RuleViolation) as caught:
            movement_reversal.reverse(
                connection, clock, actor=supervisor, movement_id=issued.id, reason="  "
            )
    assert caught.value.code == "movement.missing_reason"


def test_an_unknown_movement_is_a_refusal(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection, pytest.raises(NotFoundError) as caught:
        movement_reversal.reverse(
            connection, clock, actor=supervisor, movement_id="mov-000404", reason="typo"
        )
    assert caught.value.code == "movement.unknown"


def test_an_auditor_may_not_reverse(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    auditor: Actor,
    world: tuple[ContainerType, Party],
) -> None:
    with database.transaction() as connection:
        issued = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        with pytest.raises(RuleViolation) as caught:
            movement_reversal.reverse(
                connection, clock, actor=auditor, movement_id=issued.id, reason="checking"
            )
    assert caught.value.code == "actor.not_permitted"
