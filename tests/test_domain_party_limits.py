"""A deposit cap as it stood on a day.

The column on ``parties`` answers today. These tests are about the history beside it:
a cap raised in December must leave a November issue looking like an issue, and a cap
lifted must read as no cap rather than as the old one.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party, require_party, set_deposit_limit
from tarekeep.domain.party_limits import limit_history, limit_in_force, limits_in_force
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

TODAY = date(2026, 12, 27)


@pytest.fixture
def acme(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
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
            quantity=100,
            occurred_on=date(2026, 11, 1),
        )
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme Bakeries",
            role=PartyRole.CUSTOMER,
        )
    return database


def test_a_cap_applies_from_the_day_it_is_set(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with acme.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=50_000,
            effective_from=date(2026, 11, 1),
        )

    assert (
        limit_in_force(acme.connection, party_id=_id(acme, "ACME"), on=date(2026, 10, 31)) is None
    )
    assert (
        limit_in_force(acme.connection, party_id=_id(acme, "ACME"), on=date(2026, 11, 1)) == 50_000
    )


def test_a_raised_cap_leaves_the_earlier_day_reading_the_old_cap(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with acme.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=50_000,
            effective_from=date(2026, 11, 1),
        )
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=90_000,
            effective_from=date(2026, 12, 10),
        )

    party_id = _id(acme, "ACME")
    assert limit_in_force(acme.connection, party_id=party_id, on=date(2026, 12, 9)) == 50_000
    assert limit_in_force(acme.connection, party_id=party_id, on=date(2026, 12, 10)) == 90_000
    assert limit_in_force(acme.connection, party_id=party_id, on=TODAY) == 90_000


def test_a_lifted_cap_reads_as_no_cap_from_that_day(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with acme.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=50_000,
            effective_from=date(2026, 11, 1),
        )
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=None,
            effective_from=date(2026, 12, 5),
        )

    party_id = _id(acme, "ACME")
    assert limit_in_force(acme.connection, party_id=party_id, on=date(2026, 12, 4)) == 50_000
    assert limit_in_force(acme.connection, party_id=party_id, on=date(2026, 12, 5)) is None
    assert limits_in_force(acme.connection, on=date(2026, 12, 5)) == {
        party_id: (None, date(2026, 12, 5))
    }
    assert require_party(acme.connection, "ACME").deposit_limit_cents is None


def test_the_history_is_the_list_of_caps_in_order(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with acme.transaction() as connection:
        for limit, on in ((50_000, date(2026, 11, 1)), (90_000, date(2026, 12, 10))):
            set_deposit_limit(
                connection,
                clock,
                actor=supervisor,
                reference="ACME",
                limit_cents=limit,
                effective_from=on,
            )

    assert limit_history(acme.connection, party_id=_id(acme, "ACME")) == [
        (date(2026, 11, 1), 50_000, None),
        (date(2026, 12, 10), 90_000, None),
    ]


def test_a_cap_dated_before_the_last_one_is_refused(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A change dated backwards would rewrite what a closed month was refused for."""
    with acme.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=50_000,
            effective_from=date(2026, 11, 1),
        )
        with pytest.raises(RuleViolation) as caught:
            set_deposit_limit(
                connection,
                clock,
                actor=supervisor,
                reference="ACME",
                limit_cents=10_000,
                effective_from=date(2026, 10, 15),
            )

    assert caught.value.code == "limit.before_last"


def test_a_cap_dated_after_today_is_refused(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with acme.transaction() as connection, pytest.raises(RuleViolation) as caught:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=10_000,
            effective_from=date(2027, 1, 1),
        )

    assert caught.value.code == "limit.not_in_the_future"


def test_a_party_with_no_cap_history_has_no_cap(acme: Database) -> None:
    assert limits_in_force(acme.connection, on=TODAY) == {}


def _id(database: Database, code: str) -> str:
    return require_party(database.connection, code).id


def _issue(database: Database, clock: FixedClock, actor: Actor, on: date, quantity: int) -> None:
    movements.issue(
        database.connection,
        clock,
        actor=actor,
        type_reference="CRATE",
        party_reference="ACME",
        occurred_on=on,
        quantity=quantity,
    )


def test_an_issue_is_refused_by_the_cap_in_force_that_day(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with acme.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=5_000,
            effective_from=date(2026, 11, 1),
        )

    with pytest.raises(RuleViolation) as caught:
        _issue(acme, clock, supervisor, date(2026, 11, 2), 12)

    assert caught.value.code == "party.limit_exceeded"
    assert caught.value.details["limit_cents"] == 5_000
    assert caught.value.details["on"] == "2026-11-02"


def test_a_cap_raised_since_does_not_refuse_an_issue_dated_before_it(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """November was allowed by November's cap; a December raise cannot retroactively refuse it."""
    with acme.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=5_000,
            effective_from=date(2026, 12, 10),
        )

    _issue(acme, clock, supervisor, date(2026, 11, 2), 12)

    assert limit_in_force(acme.connection, party_id=_id(acme, "ACME"), on=date(2026, 11, 2)) is None


def test_the_same_issue_is_refused_once_the_day_has_the_cap(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with acme.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=5_000,
            effective_from=date(2026, 12, 10),
        )

    with pytest.raises(RuleViolation) as caught:
        _issue(acme, clock, supervisor, date(2026, 12, 11), 12)

    assert caught.value.code == "party.limit_exceeded"


def test_the_holding_measured_is_the_holding_that_day(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A return entered later must not make an issue look like it was over the cap."""
    with acme.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=10_000,
            effective_from=date(2026, 11, 1),
        )
    _issue(acme, clock, supervisor, date(2026, 11, 2), 18)

    with acme.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 1),
            quantity=10,
        )

    with pytest.raises(RuleViolation):
        _issue(acme, clock, supervisor, date(2026, 11, 3), 4)


def test_a_cap_change_keeps_the_reason_it_was_given(
    acme: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The amount and the date answer half the question; the reason is the other half."""
    with acme.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=50_000,
            effective_from=date(2026, 11, 1),
            note="first order, credit review pending",
        )

    history = limit_history(acme.connection, party_id=_id(acme, "ACME"))

    assert history == [(date(2026, 11, 1), 50_000, "first order, credit review pending")]
