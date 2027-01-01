"""The pool, the lots and the money, checked against each other.

The cash-side seams are in :mod:`test_money_interactions`; these are the ones where
the stock and the deposit meet: a transfer that must not count twice, a pooled damage
that has to come back through inspection, a statement whose closing value has to equal
the lots the party still holds.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import (
    ageing,
    movements,
)
from tarekeep.domain import quarantine as quarantine_report
from tarekeep.domain.audit_invariants import movements_name_the_right_sides
from tarekeep.domain.container_types import create_type, require_type, retire_type
from tarekeep.domain.holding_queries import exposure_cents, open_holdings
from tarekeep.domain.movement_writeoffs import quarantine, release, scrap
from tarekeep.domain.parties import create_party, set_active
from tarekeep.domain.pool_balances import balance_at
from tarekeep.errors import InputError, RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, ContainerType, Movement, Party
from tarekeep.store import Database

NOVEMBER = date(2026, 11, 1)
DECEMBER = date(2026, 12, 1)
TODAY = date(2026, 12, 27)


def _agree(
    connection: sqlite3.Connection, crate: ContainerType, parties: tuple[Party, ...], label: str
) -> None:
    """A party's pooled balance and its open lots are the same stock."""
    for party in parties:
        pooled = balance_at(connection, type_id=crate.id, party_id=party.id)
        lots = sum(lot.quantity_outstanding for lot in open_holdings(connection, party_id=party.id))
        assert pooled == lots, f"{label}: {party.code} {pooled} pooled against {lots} in lots"
    site = balance_at(connection, type_id=crate.id, party_id=None)
    assert site >= 0, f"{label}: the site holds {site}"


def _two_parties_with_stock(
    connection: sqlite3.Connection, clock: FixedClock, supervisor: Actor
) -> tuple[ContainerType, tuple[Party, ...], Movement]:
    """Ten crates on site, six issued to one customer, and that customer's return."""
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
    crate = require_type(connection, "CRATE")
    acme = create_party(
        connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
    )
    beta = create_party(
        connection, clock, actor=supervisor, code="BETA", name="Beta", role=PartyRole.CUSTOMER
    )
    movements.intake(
        connection,
        clock,
        actor=supervisor,
        type_reference="CRATE",
        occurred_on=date(2026, 1, 2),
        quantity=10,
    )
    movements.issue(
        connection,
        clock,
        actor=supervisor,
        type_reference="CRATE",
        party_reference="ACME",
        occurred_on=date(2026, 1, 3),
        quantity=6,
    )
    returned = movements.give_back(
        connection,
        clock,
        actor=supervisor,
        type_reference="CRATE",
        party_reference="ACME",
        occurred_on=date(2026, 1, 4),
        quantity=1,
    )
    return crate, (acme, beta), returned


def test_ageing_reads_the_day_it_is_asked_about(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A return entered in December for a November docket leaves November's ageing alone."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=10,
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 10),
            quantity=4,
        )

    november = ageing.rows(depot.connection, as_of=date(2026, 11, 30))
    december = ageing.rows(depot.connection, as_of=date(2026, 12, 20))

    assert sum(row.quantity for row in november) == 10
    assert sum(row.quantity for row in december) == 6
    assert sum(row.value_cents for row in november) == 5000
    assert sum(row.value_cents for row in december) == 3000


def test_a_party_holding_pooled_stock_cannot_be_switched_off(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=5,
        )

    with pytest.raises(RuleViolation) as raised, depot.transaction() as connection:
        set_active(connection, clock, actor=supervisor, reference="ACME", active=False)

    assert raised.value.code == "party.still_holding"
    assert exposure_cents(depot.connection) == 2500


def test_a_type_with_pooled_stock_out_cannot_be_retired(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=5,
        )

    with pytest.raises(RuleViolation) as raised, depot.transaction() as connection:
        retire_type(connection, clock, actor=supervisor, reference="CRATE", active=False)

    assert raised.value.code == "type.still_in_circulation"


def test_pooled_stock_can_be_damaged_and_comes_back_through_inspection(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A pooled type has no serial to damage, and the deposit must follow the quantity."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=10,
        )
        quarantine(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 11, 8),
            quantity=3,
            party_reference="ACME",
        )

    assert exposure_cents(depot.connection) == 3500
    assert quarantine_report.pooled_waiting(depot.connection, as_of=date(2026, 3, 20)) == []
    waiting = quarantine_report.pooled_waiting(depot.connection, as_of=date(2026, 11, 9))
    assert [(item.type_code, item.quantity) for item in waiting] == [("CRATE", 3)]

    with depot.transaction() as connection:
        release(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 11, 10),
            quantity=2,
        )
        scrap(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 11, 10),
            quantity=1,
        )

    assert quarantine_report.pooled_waiting(depot.connection, as_of=date(2026, 11, 10)) == []
    assert quarantine_report.pooled_waiting(depot.connection, as_of=date(2026, 11, 9)) == waiting
    assert movements_name_the_right_sides(depot.connection).passed
    site = depot.connection.execute(
        "SELECT quantity FROM pool_balances WHERE party_id IS NULL"
    ).fetchone()
    # 100 in, 10 out, 2 released back, 1 destroyed: the scrap leaves the pool.
    assert int(site["quantity"]) == 91
    assert exposure_cents(depot.connection) == 3500


def test_a_pooled_damage_without_a_quantity_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with pytest.raises(InputError) as raised, depot.transaction() as connection:
        quarantine(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 11, 8),
        )

    assert raised.value.code == "input.missing_quantity"


def test_scrapping_more_pooled_stock_than_the_site_holds_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A balance may not go negative, so a scrap beyond what is there is refused.

    Before scrap took its quantity off the site this could not fail; now that it does,
    the refusal is the guard that keeps the balance honest.
    """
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
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 2),
            quantity=2,
        )
        with pytest.raises(RuleViolation):
            scrap(
                connection,
                clock,
                actor=supervisor,
                type_reference="CRATE",
                occurred_on=date(2026, 1, 5),
                quantity=3,
            )
        site = connection.execute(
            "SELECT quantity FROM pool_balances WHERE party_id IS NULL"
        ).fetchone()[0]
    assert site == 2, "the refused scrap changed nothing"


def test_the_waiting_stock_carries_the_deposit_in_force(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The page says what the pool has parked in repair, at the price of the day."""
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
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 2),
            quantity=10,
        )
        quarantine(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 2, 5),
            quantity=2,
        )
        waiting = quarantine_report.pooled_waiting(connection, as_of=date(2026, 3, 20))
    assert [(item.type_code, item.quantity, item.value_cents) for item in waiting] == [
        ("CRATE", 2, 1000)
    ]
