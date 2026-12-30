"""Money that is dated: what the ledger refuses, and what a correction may follow.

A day that has not come yet cannot be posted, and a correction cannot be dated before
the receipt it cancels. These are the checks that keep the book from being written into
the future or rewritten before its own evidence, and the reports that have to agree once
one of them is refused.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import (
    daybook,
    movement_reversal,
    movements,
    periods,
    settlements,
)
from tarekeep.domain.holding_queries import exposure_cents
from tarekeep.errors import RuleViolation
from tarekeep.spec.models import Actor
from tarekeep.store import Database
from tests.money_helpers import party_id

NOVEMBER = date(2026, 11, 1)
DECEMBER = date(2026, 12, 1)
TODAY = date(2026, 12, 27)


def test_a_movement_cannot_be_dated_after_today(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with pytest.raises(RuleViolation) as raised, depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=TODAY + timedelta(days=1),
            quantity=2,
        )

    assert raised.value.code == "movement.in_future"
    assert exposure_cents(depot.connection) == 0


def test_a_settlement_dated_after_today_is_refused_and_moves_no_cash(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """Cash that has not moved yet must not sit in the position or the period totals.

    The movements refuse a future date; the settlements were the other half of the
    deposit and did not, so a collection dated next month raised the cash held while
    no statement could show the containers it was collected against.
    """
    with pytest.raises(RuleViolation) as raised, depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=3000,
            occurred_on=TODAY + timedelta(days=1),
        )

    assert raised.value.code == "settlement.in_future"
    position = settlements.position(depot.connection, party_id=party_id(depot, "ACME"))
    assert position.collected_cents == 0
    assert position.held_cents == 0
    assert (
        settlements.period_totals(
            depot.connection, period_start=NOVEMBER, period_end=date(2026, 12, 31)
        )
        == []
    )


def test_a_settlement_dated_today_is_still_accepted(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The rule refuses tomorrow, not the day the operator is working."""
    with depot.transaction() as connection:
        written = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=2500,
            occurred_on=TODAY,
        )

    assert written.amount_cents == 2500
    position = settlements.position(depot.connection, party_id=party_id(depot, "ACME"))
    assert position.held_cents == 2500


def test_reversing_a_collection_puts_the_cash_position_back(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A receipt typed as 30.00 instead of 3.00 is corrected, not edited."""
    with depot.transaction() as connection:
        wrong = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=3000,
            occurred_on=date(2026, 11, 5),
        )
        correction = settlements.reverse(
            connection,
            clock,
            actor=supervisor,
            settlement_id=wrong.id,
            reason="typed 30.00 instead of 3.00",
        )
        right = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=300,
            occurred_on=date(2026, 11, 5),
        )

    position = settlements.position(depot.connection, party_id=party_id(depot, "ACME"))
    assert correction.kind == settlements.REFUNDED
    assert correction.reverses_settlement_id == wrong.id
    assert right.amount_cents == 300
    assert position.collected_cents == 3300
    assert position.refunded_cents == 3000
    assert position.held_cents == 300


def test_a_settlement_is_corrected_once(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        written = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=1500,
            occurred_on=date(2026, 11, 6),
        )
        first = settlements.reverse(
            connection, clock, actor=supervisor, settlement_id=written.id, reason="wrong party"
        )
        with pytest.raises(RuleViolation) as raised:
            settlements.reverse(
                connection, clock, actor=supervisor, settlement_id=written.id, reason="again"
            )
        with pytest.raises(RuleViolation) as nested:
            settlements.reverse(
                connection, clock, actor=supervisor, settlement_id=first.id, reason="undo"
            )

    assert raised.value.code == "settlement.already_reversed"
    assert nested.value.code == "settlement.not_reversible"
    position = settlements.position(depot.connection, party_id=party_id(depot, "ACME"))
    assert position.held_cents == 0


def test_a_reversal_dated_in_a_closed_period_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The correction goes in the open month, or not at all."""
    with depot.transaction() as connection:
        written = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=900,
            occurred_on=date(2026, 11, 7),
        )
        periods.close(
            connection,
            clock,
            actor=supervisor,
            period_start=NOVEMBER,
            period_end=date(2026, 11, 30),
            note="November reported",
        )
        with pytest.raises(RuleViolation) as raised:
            settlements.reverse(
                connection, clock, actor=supervisor, settlement_id=written.id, reason="typo"
            )
        moved = settlements.reverse(
            connection,
            clock,
            actor=supervisor,
            settlement_id=written.id,
            reason="typo",
            on=date(2026, 12, 2),
        )

    assert raised.value.code == "period.closed"
    assert moved.occurred_on == date(2026, 12, 2)
    assert moved.reverses_settlement_id == written.id


def test_the_day_book_and_the_period_report_count_the_same_corrections(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """Two surfaces answer "how much of today was a correction"; they must agree."""
    with depot.transaction() as connection:
        wrong = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=1200,
            occurred_on=date(2026, 11, 9),
        )
        settlements.reverse(
            connection,
            clock,
            actor=supervisor,
            settlement_id=wrong.id,
            reason="wrong party",
            on=date(2026, 11, 9),
        )
        day_total = daybook.day_book(connection, day=date(2026, 11, 9)).corrections_cents
        period_total = settlements.period_corrections(
            connection, period_start=date(2026, 11, 9), period_end=date(2026, 11, 9)
        )

    assert day_total == 1200
    assert sum(period_total.values()) == day_total


def test_a_correction_cannot_be_dated_before_the_receipt_it_corrects(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """Money cannot be corrected before it moved: the pair would read backwards."""
    with depot.transaction() as connection:
        written = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=400,
            occurred_on=date(2026, 11, 12),
        )
        with pytest.raises(RuleViolation) as raised:
            settlements.reverse(
                connection,
                clock,
                actor=supervisor,
                settlement_id=written.id,
                reason="typo",
                on=date(2026, 11, 11),
            )
        later = settlements.reverse(
            connection,
            clock,
            actor=supervisor,
            settlement_id=written.id,
            reason="typo",
            on=date(2026, 11, 13),
        )

    assert raised.value.code == "settlement.reversal_before_original"
    assert later.occurred_on == date(2026, 11, 13)


def test_a_reversal_cannot_be_dated_before_the_movement_it_undoes(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A reversal dated earlier than the movement would undo it before it happened."""
    with depot.transaction() as connection:
        issued = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 15),
            quantity=2,
        )
        with pytest.raises(RuleViolation) as raised:
            movement_reversal.reverse(
                connection,
                clock,
                actor=supervisor,
                movement_id=issued.id,
                reason="wrong party",
                on=date(2026, 11, 14),
            )
        undone = movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id=issued.id,
            reason="wrong party",
            on=date(2026, 11, 16),
        )

    assert raised.value.code == "movement.reversal_before_original"
    assert undone.occurred_on == date(2026, 11, 16)


def test_a_correction_on_the_same_day_as_the_receipt_is_allowed(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The rule refuses a date before the original, not the original's own day."""
    with depot.transaction() as connection:
        written = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=250,
            occurred_on=date(2026, 11, 20),
        )
        same_day = settlements.reverse(
            connection,
            clock,
            actor=supervisor,
            settlement_id=written.id,
            reason="typo",
            on=date(2026, 11, 20),
        )

    assert same_day.occurred_on == written.occurred_on


def test_the_corrections_report_and_the_period_total_are_the_same_money(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The list an auditor reads and the total an accountant reads must agree."""
    with depot.transaction() as connection:
        for amount, on in ((900, date(2026, 11, 3)), (1500, date(2026, 11, 4))):
            written = settlements.record(
                connection,
                clock,
                actor=supervisor,
                party_reference="ACME",
                kind=settlements.COLLECTED,
                amount_cents=amount,
                occurred_on=on,
            )
            settlements.reverse(
                connection, clock, actor=supervisor, settlement_id=written.id, reason="typo"
            )
        listed = settlements.corrections_in(
            connection, period_start=NOVEMBER, period_end=date(2026, 11, 30)
        )
        per_party = settlements.period_corrections(
            connection, period_start=NOVEMBER, period_end=date(2026, 11, 30)
        )

    assert len(listed) == 2
    assert sum(item.amount_cents for item in listed) == sum(per_party.values()) == 2400
