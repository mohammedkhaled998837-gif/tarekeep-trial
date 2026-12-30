"""Movements: issuing, returning and transferring deposit stock."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.container_types import change_rate
from tarekeep.domain.holding_queries import exposure_cents, open_holdings, outstanding_quantity
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import MovementKind
from tarekeep.spec.models import Actor
from tarekeep.store import Database
from tests.conftest import World

JANUARY = date(2026, 1, 1)
MARCH = date(2026, 3, 1)


def test_issue_opens_a_holding_at_the_rate_in_force(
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
            serials=("K-1", "K-2"),
        )
    assert movement.kind is MovementKind.ISSUE
    assert movement.quantity == 2
    assert movement.from_party_id is None
    assert movement.to_party_id == world.acme.id
    lots = open_holdings(database.connection, party_id=world.acme.id)
    assert len(lots) == 1
    assert lots[0].rate_cents == 3000
    assert lots[0].quantity_outstanding == 2
    assert exposure_cents(database.connection, party_id=world.acme.id) == 6000
    assert (
        outstanding_quantity(database.connection, party_id=world.acme.id, type_id=world.keg.id) == 2
    )


def test_issue_links_the_containers_it_moved(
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
            serials=("K-1", "K-2"),
        )
        linked = connection.execute(
            "SELECT container_id FROM movement_containers "
            "WHERE movement_id = ? ORDER BY container_id",
            (movement.id,),
        ).fetchall()
    assert [row[0] for row in linked] == ["ctr-000001", "ctr-000002"]


def test_issue_at_a_new_rate_keeps_the_old_lot_separate(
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
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference="KEG50",
            deposit_cents=3500,
            effective_from=MARCH,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=MARCH,
            serials=("K-3",),
        )
    lots = open_holdings(database.connection, party_id=world.acme.id)
    assert [(lot.rate_cents, lot.quantity_outstanding) for lot in lots] == [(3000, 2), (3500, 1)]
    assert exposure_cents(database.connection, party_id=world.acme.id) == 9500


def test_return_consumes_the_oldest_lot_first(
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
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference="KEG50",
            deposit_cents=3500,
            effective_from=MARCH,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=MARCH,
            serials=("K-3",),
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=MARCH,
            serials=("K-1", "K-2"),
        )
    lots = open_holdings(database.connection, party_id=world.acme.id)
    assert [(lot.rate_cents, lot.quantity_outstanding) for lot in lots] == [(3500, 1)]
    assert exposure_cents(database.connection, party_id=world.acme.id) == 3500


def test_returning_more_than_the_party_holds_is_refused(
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
        with pytest.raises(RuleViolation) as caught:
            movements.give_back(
                connection,
                clock,
                actor=supervisor,
                type_reference="KEG50",
                party_reference="ACME",
                occurred_on=JANUARY,
                serials=("K-2",),
            )
    assert caught.value.code == "container.not_held"


def test_issuing_an_unavailable_container_is_refused(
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
        with pytest.raises(RuleViolation) as caught:
            movements.issue(
                connection,
                clock,
                actor=supervisor,
                type_reference="KEG50",
                party_reference="BETA",
                occurred_on=JANUARY,
                serials=("K-1",),
            )
    assert caught.value.code == "container.not_available"
    assert caught.value.details["serial"] == "K-1"


def test_transfer_moves_the_lot_with_its_original_terms(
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
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            from_reference="ACME",
            to_reference="BETA",
            occurred_on=date(2026, 2, 1),
            serials=("K-1",),
        )
    assert exposure_cents(database.connection, party_id=world.acme.id) == 3000
    beta_lots = open_holdings(database.connection, party_id=world.beta.id)
    assert len(beta_lots) == 1
    assert beta_lots[0].rate_cents == 3000
    assert beta_lots[0].issued_on == JANUARY
    assert beta_lots[0].quantity_outstanding == 1


def test_transfer_to_a_carrier_puts_the_container_in_transit(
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
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            from_reference="ACME",
            to_reference="HAUL",
            occurred_on=date(2026, 2, 1),
            serials=("K-1",),
        )
    row = database.connection.execute(
        "SELECT state, holder_party_id FROM containers WHERE serial = 'K-1'"
    ).fetchone()
    assert row["state"] == "in_transit"
    assert row["holder_party_id"] == world.carrier.id


def test_transfer_to_the_same_party_is_refused(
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
        with pytest.raises(RuleViolation) as caught:
            movements.hand_over(
                connection,
                clock,
                actor=supervisor,
                type_reference="KEG50",
                from_reference="ACME",
                to_reference="ACME",
                occurred_on=JANUARY,
                serials=("K-1",),
            )
    assert caught.value.code == "movement.same_location"
