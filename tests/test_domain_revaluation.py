"""Pricing the outstanding holding at a rate nobody was charged.

A proposal has to stay a proposal: the book values every lot at its own rate, and the
report puts a second number beside it. These tests pin both halves - the proposal
moves with the quantity of the day, and the book does not move at all.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.container_types import create_type, require_type
from tarekeep.domain.holding_queries import exposure_cents
from tarekeep.domain.parties import create_party, require_party
from tarekeep.domain.revaluation import revaluation
from tarekeep.errors import InputError
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """Crates at 5.00: ten out to one customer, four to another."""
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
        for code, name in (("ACME", "Acme Bakeries"), ("BORE", "Borealis Foods")):
            create_party(
                connection,
                clock,
                actor=supervisor,
                code=code,
                name=name,
                role=PartyRole.CUSTOMER,
            )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            quantity=50,
            occurred_on=date(2026, 11, 30),
        )
        for party, quantity, on in (
            ("ACME", 10, date(2026, 12, 1)),
            ("BORE", 4, date(2026, 12, 3)),
        ):
            movements.issue(
                connection,
                clock,
                actor=supervisor,
                type_reference="CRATE",
                party_reference=party,
                occurred_on=on,
                quantity=quantity,
            )
    return database


def test_a_higher_rate_lifts_the_proposal_and_leaves_the_book_alone(depot: Database) -> None:
    crate = require_type(depot.connection, "CRATE")
    before = exposure_cents(depot.connection)

    holding = revaluation(
        depot.connection, type_id=crate.id, new_rate_cents=800, on=date(2026, 12, 20)
    )

    assert holding.quantity == 14
    assert holding.book_cents == 7000
    assert holding.at_rate_cents == 11200
    assert holding.delta_cents == 4200
    assert [line.quantity for line in holding.lines] == [10, 4]
    assert exposure_cents(depot.connection) == before


def test_a_lower_rate_cuts_the_proposal_by_the_same_rule(depot: Database) -> None:
    crate = require_type(depot.connection, "CRATE")

    holding = revaluation(
        depot.connection, type_id=crate.id, new_rate_cents=200, on=date(2026, 12, 20)
    )

    assert holding.at_rate_cents == 2800
    assert holding.delta_cents == -4200


def test_the_proposal_reads_the_day_it_is_asked_about(depot: Database) -> None:
    """One customer's crates had not gone out yet on the first, so they are not priced."""
    crate = require_type(depot.connection, "CRATE")
    acme = require_party(depot.connection, "ACME")

    early = revaluation(
        depot.connection, type_id=crate.id, new_rate_cents=800, on=date(2026, 12, 1)
    )
    later = revaluation(
        depot.connection, type_id=crate.id, new_rate_cents=800, on=date(2026, 12, 3)
    )

    assert [(line.party_id, line.quantity) for line in early.lines] == [(acme.id, 10)]
    assert early.quantity == 10
    assert later.quantity == 14


def test_a_return_after_the_day_leaves_that_day_priced_as_it_stood(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    crate = require_type(depot.connection, "CRATE")
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="BORE",
            occurred_on=date(2026, 12, 20),
            quantity=4,
        )

    on_the_nineteenth = revaluation(
        depot.connection, type_id=crate.id, new_rate_cents=800, on=date(2026, 12, 19)
    )
    today = revaluation(
        depot.connection, type_id=crate.id, new_rate_cents=800, on=date(2026, 12, 21)
    )

    assert on_the_nineteenth.quantity == 14
    assert today.quantity == 10


def test_a_type_with_nothing_out_prices_to_nothing(depot: Database) -> None:
    crate = require_type(depot.connection, "CRATE")

    holding = revaluation(
        depot.connection, type_id=crate.id, new_rate_cents=800, on=date(2026, 1, 2)
    )

    assert holding.lines == ()
    assert holding.delta_cents == 0


def test_a_negative_rate_is_refused(depot: Database) -> None:
    crate = require_type(depot.connection, "CRATE")

    with pytest.raises(InputError):
        revaluation(depot.connection, type_id=crate.id, new_rate_cents=-1, on=date(2026, 12, 20))
