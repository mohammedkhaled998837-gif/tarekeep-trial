"""The month-by-month liability: which months it reads, and what a month keeps.

The point of the report is that a closed month keeps the figure it had, so most of
these tests are about dates rather than money: the month that has not ended is read
today, the month before is read on its last day, and a later return leaves both alone.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.container_types import create_type, require_type
from tarekeep.domain.liability_trend import liability_trend, month_ends
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """Crates at 5.00: ten out in October, four more in December."""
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
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="BORE",
            occurred_on=date(2026, 12, 3),
            quantity=4,
        )
    return database


def test_the_month_ends_run_back_from_the_day_asked_about() -> None:
    assert month_ends(upto=date(2026, 12, 20), months=3) == [
        date(2026, 10, 31),
        date(2026, 11, 30),
        date(2026, 12, 20),
    ]


def test_the_month_ends_cross_a_year_boundary() -> None:
    assert month_ends(upto=date(2027, 2, 14), months=4) == [
        date(2026, 11, 30),
        date(2026, 12, 31),
        date(2027, 1, 31),
        date(2027, 2, 14),
    ]


def test_a_month_that_has_ended_is_read_on_its_last_day() -> None:
    """The day asked about is inside December, so December is read on the twentieth."""
    assert month_ends(upto=date(2026, 12, 31), months=2)[-1] == date(2026, 12, 31)


def test_the_trend_reads_each_month_at_its_end(depot: Database) -> None:
    reading = liability_trend(depot.connection, upto=date(2026, 12, 20), months=3)

    assert [point.value_cents for point in reading.points] == [5000, 5000, 7000]
    assert [point.quantity for point in reading.points] == [10, 10, 14]
    assert reading.change_cents == 2000


def test_the_trend_can_read_one_type(depot: Database) -> None:
    crate = require_type(depot.connection, "CRATE")

    reading = liability_trend(depot.connection, upto=date(2026, 12, 20), months=2, type_id=crate.id)

    assert [point.value_cents for point in reading.points] == [5000, 7000]


def test_a_return_entered_later_leaves_a_closed_month_alone(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The twentieth's point was read on the twentieth; a later return must not move it."""
    before = liability_trend(depot.connection, upto=date(2026, 12, 20), months=2)
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="BORE",
            occurred_on=date(2026, 12, 24),
            quantity=4,
        )

    after = liability_trend(depot.connection, upto=date(2026, 12, 20), months=2)

    assert before.points == after.points
    assert after.points[-1].value_cents == 7000


def test_a_single_month_has_nothing_to_compare(depot: Database) -> None:
    reading = liability_trend(depot.connection, upto=date(2026, 12, 20), months=1)

    assert reading.change_cents == 0


@pytest.mark.parametrize("months", [0, -3, 61])
def test_the_window_is_bounded(months: int) -> None:
    with pytest.raises(InputError):
        month_ends(upto=date(2026, 12, 20), months=months)
