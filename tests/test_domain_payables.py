"""Refundable money aged by how long it has waited.

The buckets are the deposit-ageing buckets, so most of these tests are about which
party lands where and that the total is the sum of the buckets, not a second sum of
the same money.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements, settlements
from tarekeep.domain.ageing import BUCKETS
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party
from tarekeep.domain.payables import payables
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """Two customers ahead on cash: one paid in October, one in December."""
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
        for code in ("ACME", "BORE"):
            create_party(
                connection,
                clock,
                actor=supervisor,
                code=code,
                name=code.title(),
                role=PartyRole.CUSTOMER,
            )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=4000,
            occurred_on=date(2026, 10, 1),
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="BORE",
            kind=settlements.COLLECTED,
            amount_cents=1500,
            occurred_on=date(2026, 12, 10),
        )
    return database


def test_the_longest_wait_comes_first(depot: Database) -> None:
    aged = payables(depot.connection, on=date(2026, 12, 20))

    assert [line.party_code for line in aged.lines] == ["ACME", "BORE"]
    assert aged.lines[0].age_days == 80
    assert aged.lines[1].age_days == 10


def test_the_money_lands_in_the_bucket_of_its_age(depot: Database) -> None:
    aged = payables(depot.connection, on=date(2026, 12, 20))

    assert aged.lines[0].bucket == "61-90"
    assert aged.lines[1].bucket == "0-30"


def test_the_buckets_add_up_to_the_total(depot: Database) -> None:
    aged = payables(depot.connection, on=date(2026, 12, 20))

    assert aged.total_cents == 5500
    assert sum(aged.buckets.values()) == aged.total_cents
    assert aged.buckets["61-90"] == 4000
    assert aged.buckets["0-30"] == 1500
    assert set(aged.buckets) == {label for label, _ in BUCKETS}


def test_the_oldest_party_is_named(depot: Database) -> None:
    aged = payables(depot.connection, on=date(2026, 12, 20))

    assert aged.oldest is not None
    assert aged.oldest.party_code == "ACME"
    assert aged.oldest.since == date(2026, 10, 1)


def test_a_party_that_owes_more_than_it_paid_is_not_aged(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """BORE paid 15.00 and then took 20.00 of stock: it is behind, not owed anything."""
    with depot.transaction() as connection:
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            quantity=10,
            occurred_on=date(2026, 12, 1),
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="BORE",
            occurred_on=date(2026, 12, 11),
            quantity=4,
        )

    aged = payables(depot.connection, on=date(2026, 12, 20))

    assert all(line.party_code != "BORE" for line in aged.lines)


def test_the_threshold_is_honoured(depot: Database) -> None:
    aged = payables(depot.connection, on=date(2026, 12, 20), min_cents=2000)

    assert [line.party_code for line in aged.lines] == ["ACME"]
    assert aged.buckets["0-30"] == 0
