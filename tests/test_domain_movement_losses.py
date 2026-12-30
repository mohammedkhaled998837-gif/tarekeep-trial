"""Movements: loss, damage, pooled stock and the signature."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.holding_queries import exposure_cents
from tarekeep.domain.movement_writeoffs import quarantine, release, scrap, write_off
from tarekeep.domain.pool_balances import balance_at
from tarekeep.errors import InputError, RuleViolation
from tarekeep.spec.enums import ContainerState
from tarekeep.spec.models import Actor
from tarekeep.store import Database
from tests.conftest import World

JANUARY = date(2026, 1, 1)
MARCH = date(2026, 3, 1)


def test_loss_forfeits_the_deposit(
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
        movement = write_off(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 2, 1),
            serials=("K-1",),
        )
        consumed = connection.execute(
            "SELECT quantity FROM holding_consumptions WHERE movement_id = ?",
            (movement.id,),
        ).fetchone()
    assert consumed["quantity"] == 1
    assert exposure_cents(database.connection, party_id=world.acme.id) == 3000
    row = database.connection.execute(
        "SELECT state FROM containers WHERE serial = 'K-1'"
    ).fetchone()
    assert row["state"] == "lost"


def test_damage_quarantines_and_refunds(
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
            serials=("K-1",),
        )
        quarantine(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 2, 1),
            serials=("K-1",),
        )
    assert exposure_cents(database.connection, party_id=world.acme.id) == 0
    row = database.connection.execute(
        "SELECT state, holder_party_id FROM containers WHERE serial = 'K-1'"
    ).fetchone()
    assert row["state"] == "quarantine"
    assert row["holder_party_id"] is None


def test_release_returns_a_quarantined_container_to_service(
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
            serials=("K-1",),
        )
        quarantine(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 2, 1),
            serials=("K-1",),
        )
        release(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            occurred_on=date(2026, 2, 2),
            serials=("K-1",),
        )
    row = database.connection.execute(
        "SELECT state FROM containers WHERE serial = 'K-1'"
    ).fetchone()
    assert row["state"] == ContainerState.AVAILABLE.value


def test_scrap_retires_a_quarantined_container(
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
            serials=("K-1",),
        )
        quarantine(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 2, 1),
            serials=("K-1",),
        )
        scrap(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            occurred_on=date(2026, 2, 3),
            serials=("K-1",),
        )
    row = database.connection.execute(
        "SELECT state, retired_on FROM containers WHERE serial = 'K-1'"
    ).fetchone()
    assert row["state"] == "scrapped"
    assert row["retired_on"] == "2026-02-03"


def test_pooled_issue_and_return_move_balances(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=40,
        )
        assert balance_at(connection, type_id=world.crate.id, party_id=None) == 60
        assert balance_at(connection, type_id=world.crate.id, party_id=world.acme.id) == 40
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=15,
        )
    assert balance_at(database.connection, type_id=world.crate.id, party_id=None) == 75
    assert balance_at(database.connection, type_id=world.crate.id, party_id=world.acme.id) == 25
    assert exposure_cents(database.connection, party_id=world.acme.id) == 25 * 500


def test_pooled_return_beyond_the_balance_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=10,
        )
        with pytest.raises(RuleViolation) as caught:
            movements.give_back(
                connection,
                clock,
                actor=supervisor,
                type_reference="CRATE",
                party_reference="ACME",
                occurred_on=JANUARY,
                quantity=11,
            )
    assert caught.value.code == "pool.insufficient"


def test_pooled_types_reject_serials_and_serial_types_reject_quantities(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        with pytest.raises(InputError) as pooled:
            movements.issue(
                connection,
                clock,
                actor=supervisor,
                type_reference="CRATE",
                party_reference="ACME",
                occurred_on=JANUARY,
                serials=("K-1",),
            )
        with pytest.raises(InputError) as serial:
            movements.issue(
                connection,
                clock,
                actor=supervisor,
                type_reference="KEG50",
                party_reference="ACME",
                occurred_on=JANUARY,
                quantity=3,
            )
    assert pooled.value.code == "input.serials_on_pooled_type"
    assert serial.value.code == "input.quantity_on_serial_type"


def test_duplicate_serials_in_one_movement_are_refused(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection, pytest.raises(InputError) as caught:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "k-1"),
        )
    assert caught.value.code == "input.duplicate_serial"


def test_a_serial_of_another_type_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO container_types "
            "(id, code, name, tracking, active, created_at, created_by) "
            "VALUES ('cty-000900', 'TRAY', 'Tray', 'serial', 1, "
            "'2026-01-01T00:00:00+00:00', ?)",
            (supervisor.id,),
        )
        with pytest.raises(RuleViolation) as caught:
            movements.issue(
                connection,
                clock,
                actor=supervisor,
                type_reference="TRAY",
                party_reference="ACME",
                occurred_on=JANUARY,
                serials=("K-1",),
            )
    assert caught.value.code == "container.wrong_type"


def test_movements_are_signed_and_carry_the_reference(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        movement = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
            reference=" docket 4411 ",
            note="morning run",
        )
    assert movement.reference == "docket 4411"
    assert movement.note == "morning run"
    assert movement.actor_id == supervisor.id
    row = database.connection.execute(
        "SELECT action, actor_id FROM audit_events WHERE entity_id = ?", (movement.id,)
    ).fetchone()
    assert row["action"] == "movement.issue"
    assert row["actor_id"] == supervisor.id


def test_an_auditor_cannot_record_a_movement(
    database: Database, clock: FixedClock, supervisor: Actor, world: World, auditor: Actor
) -> None:
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        movements.issue(
            connection,
            clock,
            actor=auditor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
    assert caught.value.code == "actor.not_permitted"
