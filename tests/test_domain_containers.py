"""Container registration, lookup and the transition it persists."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain.audit import events_for
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import (
    clean_serial,
    find_container,
    list_containers,
    register,
    require_container,
    state_counts,
    transition,
)
from tarekeep.domain.parties import create_party
from tarekeep.domain.transitions import next_state
from tarekeep.errors import ConflictError, InputError, NotFoundError, RuleViolation
from tarekeep.spec.enums import ContainerState, MovementKind, PartyRole, Tracking
from tarekeep.spec.models import Actor, Container, ContainerType
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)


def keg_type(
    database: Database, clock: FixedClock, supervisor: Actor, *, code: str = "KEG50"
) -> ContainerType:
    with database.transaction() as connection:
        return create_type(
            connection,
            clock,
            actor=supervisor,
            code=code,
            name="Fifty litre keg",
            tracking=Tracking.SERIAL,
            deposit_cents=3000,
            effective_from=JANUARY,
        )


def register_keg(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    *,
    serial: str = "K-1001",
    type_reference: str = "KEG50",
) -> Container:
    with database.transaction() as connection:
        return register(
            connection,
            clock,
            actor=supervisor,
            serial=serial,
            type_reference=type_reference,
            acquired_on=JANUARY,
        )


def test_register_puts_a_container_on_site(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg_type(database, clock, supervisor)
    container = register_keg(database, clock, supervisor)
    assert container.id == "ctr-000001"
    assert container.serial == "K-1001"
    assert container.state is ContainerState.AVAILABLE
    assert container.holder_party_id is None
    assert container.acquired_on == JANUARY


@pytest.mark.parametrize(("raw", "expected"), [("k-1001", "K-1001"), ("  ab12 ", "AB12")])
def test_clean_serial_normalises(raw: str, expected: str) -> None:
    assert clean_serial(raw) == expected


@pytest.mark.parametrize("raw", ["", "A", "-KEG", "KEG 1", "KEG_1", "A" * 33])
def test_clean_serial_refuses_anything_else(raw: str) -> None:
    with pytest.raises(InputError) as caught:
        clean_serial(raw)
    assert caught.value.code == "input.invalid_serial"


def test_duplicate_serial_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg_type(database, clock, supervisor)
    register_keg(database, clock, supervisor)
    with database.transaction() as connection, pytest.raises(ConflictError) as caught:
        register(
            connection,
            clock,
            actor=supervisor,
            serial="k-1001",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
    assert caught.value.code == "container.duplicate_serial"


def test_pooled_types_have_no_serials(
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
            effective_from=JANUARY,
        )
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        register(
            connection,
            clock,
            actor=supervisor,
            serial="C-1",
            type_reference="CRATE",
            acquired_on=JANUARY,
        )
    assert caught.value.code == "container.pooled_type"


def test_registering_against_a_retired_type_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg_type(database, clock, supervisor)
    with database.transaction() as connection:
        connection.execute("UPDATE container_types SET active = 0 WHERE code = 'KEG50'")
        with pytest.raises(RuleViolation) as caught:
            register(
                connection,
                clock,
                actor=supervisor,
                serial="K-2002",
                type_reference="KEG50",
                acquired_on=JANUARY,
            )
    assert caught.value.code == "type.inactive"


def test_operator_may_not_register_containers(
    database: Database, clock: FixedClock, supervisor: Actor, operator: Actor
) -> None:
    keg_type(database, clock, supervisor)
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        register(
            connection,
            clock,
            actor=operator,
            serial="K-1001",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
    assert caught.value.code == "actor.not_permitted"


def test_lookup_by_serial_and_id(database: Database, clock: FixedClock, supervisor: Actor) -> None:
    keg_type(database, clock, supervisor)
    container = register_keg(database, clock, supervisor)
    assert find_container(database.connection, "k-1001") == container
    assert find_container(database.connection, container.id) == container
    assert find_container(database.connection, "K-9999") is None
    with pytest.raises(NotFoundError) as caught:
        require_container(database.connection, "K-9999")
    assert caught.value.code == "container.unknown"


def test_issue_and_return_move_the_container(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg_type(database, clock, supervisor)
    with database.transaction() as connection:
        customer = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        container = register(
            connection,
            clock,
            actor=supervisor,
            serial="K-1001",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
        issued = transition(
            connection,
            clock,
            actor=supervisor,
            container=container,
            kind=MovementKind.ISSUE,
            new_state=next_state(container.state, MovementKind.ISSUE),
            holder_party_id=customer.id,
            occurred_on=JANUARY,
        )
        assert issued.state is ContainerState.ISSUED
        assert issued.holder_party_id == customer.id
        returned = transition(
            connection,
            clock,
            actor=supervisor,
            container=issued,
            kind=MovementKind.RETURN,
            new_state=next_state(issued.state, MovementKind.RETURN),
            holder_party_id=None,
            occurred_on=date(2026, 2, 1),
        )
    assert returned.state is ContainerState.AVAILABLE
    assert returned.holder_party_id is None
    events = events_for(database.connection, entity_type="container", entity_id=container.id)
    assert [event.action for event in events] == [
        "container.register",
        "container.issue",
        "container.return",
    ]


def test_scrapping_stamps_the_retirement_date(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg_type(database, clock, supervisor)
    with database.transaction() as connection:
        container = register(
            connection,
            clock,
            actor=supervisor,
            serial="K-1001",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
        damaged = transition(
            connection,
            clock,
            actor=supervisor,
            container=container,
            kind=MovementKind.DAMAGE,
            new_state=next_state(container.state, MovementKind.DAMAGE),
            holder_party_id=None,
            occurred_on=date(2026, 2, 1),
        )
        scrapped = transition(
            connection,
            clock,
            actor=supervisor,
            container=damaged,
            kind=MovementKind.SCRAP,
            new_state=next_state(damaged.state, MovementKind.SCRAP),
            holder_party_id=None,
            occurred_on=date(2026, 3, 1),
        )
    assert scrapped.state is ContainerState.SCRAPPED
    assert scrapped.retired_on == date(2026, 3, 1)


def test_a_scrapped_container_cannot_move_again(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg_type(database, clock, supervisor)
    with database.transaction() as connection:
        container = register(
            connection,
            clock,
            actor=supervisor,
            serial="K-1001",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
        damaged = transition(
            connection,
            clock,
            actor=supervisor,
            container=container,
            kind=MovementKind.DAMAGE,
            new_state=ContainerState.QUARANTINE,
            holder_party_id=None,
            occurred_on=JANUARY,
        )
        scrapped = transition(
            connection,
            clock,
            actor=supervisor,
            container=damaged,
            kind=MovementKind.SCRAP,
            new_state=ContainerState.SCRAPPED,
            holder_party_id=None,
            occurred_on=JANUARY,
        )
        with pytest.raises(RuleViolation) as caught:
            transition(
                connection,
                clock,
                actor=supervisor,
                container=scrapped,
                kind=MovementKind.RETURN,
                new_state=ContainerState.AVAILABLE,
                holder_party_id=None,
                occurred_on=JANUARY,
            )
    assert caught.value.code == "state.terminal"


def test_list_and_count_by_state(database: Database, clock: FixedClock, supervisor: Actor) -> None:
    keg_type(database, clock, supervisor)
    register_keg(database, clock, supervisor, serial="K-1001")
    register_keg(database, clock, supervisor, serial="K-1002")
    listed = list_containers(database.connection)
    assert [container.serial for container in listed] == ["K-1001", "K-1002"]
    assert list_containers(database.connection, state=ContainerState.ISSUED) == []
    assert state_counts(database.connection) == {"available": 2}
