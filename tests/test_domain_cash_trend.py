"""The deposit cash against the deposit owed, read at each month end.

The point of the report is that both halves are cut off on the same day, so most of
these tests move one side after a month has ended and check that month's row has not
moved: a December collection cannot explain a November gap.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements, settlements
from tarekeep.domain.cash_trend import cash_trend
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party
from tarekeep.domain.settlement_queries import cash_held_as_of
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """Crates at 5.00: ten out in October, 50.00 collected in November."""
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
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            quantity=50,
            occurred_on=date(2026, 9, 30),
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 10, 12),
            quantity=10,
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=5000,
            occurred_on=date(2026, 11, 5),
        )
    return database


def test_cash_held_is_the_cash_of_that_day(depot: Database) -> None:
    assert cash_held_as_of(depot.connection, on=date(2026, 11, 4)) == 0
    assert cash_held_as_of(depot.connection, on=date(2026, 11, 5)) == 5000


def test_a_refund_takes_the_cash_back_down(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.REFUNDED,
            note="Advance against stock still out",
            amount_cents=2000,
            occurred_on=date(2026, 11, 20),
        )

    assert cash_held_as_of(depot.connection, on=date(2026, 11, 19)) == 5000
    assert cash_held_as_of(depot.connection, on=date(2026, 11, 20)) == 3000


def test_the_month_end_rows_pair_the_two_halves_on_the_same_day(depot: Database) -> None:
    reading = cash_trend(depot.connection, upto=date(2026, 12, 20), months=3)

    assert [point.on for point in reading.points] == [
        date(2026, 10, 31),
        date(2026, 11, 30),
        date(2026, 12, 20),
    ]
    assert [point.held_cents for point in reading.points] == [0, 5000, 5000]
    assert [point.owed_cents for point in reading.points] == [5000, 5000, 5000]
    assert [point.difference_cents for point in reading.points] == [-5000, 0, 0]


def test_a_collection_entered_later_leaves_the_closed_month_alone(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """November's gap was read on the thirtieth; a December receipt cannot explain it."""
    before = cash_trend(depot.connection, upto=date(2026, 11, 30), months=1)
    with depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=1500,
            occurred_on=date(2026, 12, 3),
        )

    after = cash_trend(depot.connection, upto=date(2026, 11, 30), months=1)

    assert before.points == after.points
    assert after.points[-1].held_cents == 5000


def test_the_gap_movement_is_the_difference_between_the_ends(depot: Database) -> None:
    reading = cash_trend(depot.connection, upto=date(2026, 12, 20), months=3)

    assert reading.moved_cents == 5000
    assert reading.last is not None
    assert reading.last.difference_cents == 0


def test_one_month_has_nothing_to_compare(depot: Database) -> None:
    reading = cash_trend(depot.connection, upto=date(2026, 12, 20), months=1)

    assert reading.moved_cents == 0


def test_a_refund_dated_before_the_collection_that_paid_for_it_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """Cash held now is not the cash the day had, and a refund is paid out of that day."""
    with pytest.raises(RuleViolation) as caught, depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.REFUNDED,
            amount_cents=2000,
            occurred_on=date(2026, 11, 4),
        )

    assert caught.value.code == "settlement.refund_exceeds_held"


def test_a_refund_dated_after_the_collection_goes_through(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.REFUNDED,
            note="Advance against stock still out",
            amount_cents=2000,
            occurred_on=date(2026, 11, 6),
        )

    assert cash_held_as_of(depot.connection, on=date(2026, 11, 6)) == 3000


def test_the_cash_trend_can_be_read_for_one_party(depot: Database) -> None:
    acme = depot.connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]

    reading = cash_trend(depot.connection, upto=date(2026, 12, 20), months=2, party_id=str(acme))

    assert [point.held_cents for point in reading.points] == [5000, 5000]
    assert [point.owed_cents for point in reading.points] == [5000, 5000]
