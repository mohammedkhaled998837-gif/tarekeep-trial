"""Features that touch money, checked against each other.

Each of these paths is right on its own. What goes wrong in a ledger is the seam:
a loss that the statement counts and the exposure report does not, a write-off run
that leaves the liability standing, a transfer that moves value for one party and
not the other. So every test here builds one scenario out of two or three features
and asserts the same number from every report that claims to know it.
"""

from __future__ import annotations

from datetime import date

from tarekeep.clock import FixedClock
from tarekeep.domain import (
    aged_loss,
    movements,
    overview,
    settlements,
    statement_disputes,
    statements,
    summary,
)
from tarekeep.domain.holding_queries import exposure_cents
from tarekeep.domain.movement_writeoffs import write_off
from tarekeep.spec.models import Actor
from tarekeep.store import Database
from tests.money_helpers import party_id, statement

NOVEMBER = date(2026, 11, 1)
DECEMBER = date(2026, 12, 1)
TODAY = date(2026, 12, 27)


def test_a_return_and_a_loss_leave_every_report_agreeing(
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
            quantity=10,
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 20),
            quantity=4,
        )
        write_off(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 25),
            quantity=2,
        )

    issued = statement(
        depot, clock, supervisor, party="ACME", start=NOVEMBER, end=date(2026, 11, 30)
    )

    assert issued.issued_value_cents == 5000
    assert issued.refunded_value_cents == 2000
    assert issued.forfeited_value_cents == 1000
    assert issued.closing_value_cents == 2000
    assert exposure_cents(depot.connection) == issued.closing_value_cents


def test_a_write_off_run_shows_up_in_the_month_and_leaves_no_liability(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            quantity=3,
        )
        before = exposure_cents(connection)

    with depot.transaction() as connection:
        written = aged_loss.run(connection, clock, actor=supervisor, as_of=TODAY, dry_run=False)

    after = exposure_cents(depot.connection)
    december = statement(
        depot, clock, supervisor, party="ACME", start=DECEMBER, end=date(2026, 12, 31)
    )

    assert written.value_cents == 1500
    assert before - after == written.value_cents
    assert december.forfeited_value_cents == written.value_cents
    assert december.closing_value_cents == 0


def test_a_write_off_run_twice_writes_the_same_amount_once(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            quantity=3,
        )

    with depot.transaction() as connection:
        first = aged_loss.run(connection, clock, actor=supervisor, as_of=TODAY, dry_run=False)
    with depot.transaction() as connection:
        second = aged_loss.run(connection, clock, actor=supervisor, as_of=TODAY, dry_run=False)

    assert first.value_cents == 1500
    assert second.value_cents == 0


def test_a_transfer_moves_the_liability_and_both_statements_say_so(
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
            quantity=6,
        )
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            from_reference="ACME",
            to_reference="BORE",
            occurred_on=date(2026, 11, 18),
            quantity=6,
        )

    acme = statement(depot, clock, supervisor, party="ACME", start=NOVEMBER, end=date(2026, 11, 30))
    bore = statement(depot, clock, supervisor, party="BORE", start=NOVEMBER, end=date(2026, 11, 30))

    assert acme.closing_value_cents == 0
    assert bore.closing_value_cents == 3000
    assert exposure_cents(depot.connection, party_id=party_id(depot, "BORE")) == 3000
    assert exposure_cents(depot.connection, party_id=party_id(depot, "ACME")) == 0


def test_deposit_cash_does_not_move_the_liability(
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
            quantity=6,
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=3000,
            occurred_on=date(2026, 11, 5),
        )

    issued = statement(
        depot, clock, supervisor, party="ACME", start=NOVEMBER, end=date(2026, 11, 30)
    )
    position = settlements.position(depot.connection, party_id=party_id(depot, "ACME"))

    assert issued.closing_value_cents == 3000
    assert position.held_cents == 3000
    assert position.difference_cents == 0


def test_a_corrected_statement_still_closes_at_the_liability(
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
            quantity=6,
        )
    first = statement(
        depot, clock, supervisor, party="ACME", start=NOVEMBER, end=date(2026, 11, 30)
    )
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 28),
            quantity=2,
        )
        assert first.id is not None
        corrected = statements.supersede(
            connection,
            clock,
            actor=supervisor,
            statement_id=first.id,
            reason="late return",
            require_stale=False,
        )

    assert corrected.closing_value_cents == 2000
    assert corrected.closing_value_cents == exposure_cents(depot.connection)


def test_the_period_summary_closes_where_the_statement_does(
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
            quantity=10,
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 20),
            quantity=3,
        )

    issued = statement(
        depot, clock, supervisor, party="ACME", start=NOVEMBER, end=date(2026, 11, 30)
    )
    read = summary.summarise(depot.connection, period_start=NOVEMBER, period_end=date(2026, 11, 30))

    assert read.closing_cents == issued.closing_value_cents
    assert read.opening_cents == issued.opening_value_cents


def test_the_morning_screen_agrees_with_the_liability(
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
            quantity=4,
        )

    found = overview.overview(depot.connection, as_of=TODAY)

    assert found.exposure_cents == exposure_cents(depot.connection) == 2000


def test_an_uphold_does_not_move_money_by_itself(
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
            quantity=4,
        )
    issued = statement(
        depot, clock, supervisor, party="ACME", start=NOVEMBER, end=date(2026, 11, 30)
    )
    assert issued.id is not None

    with depot.transaction() as connection:
        raised = statement_disputes.raise_dispute(
            connection,
            clock,
            actor=supervisor,
            statement_reference=issued.id,
            reason="count is wrong",
        )
        statement_disputes.resolve_dispute(
            connection,
            clock,
            actor=supervisor,
            reference=raised.id,
            upheld=True,
            note="dockets agree",
        )

    assert exposure_cents(depot.connection) == issued.closing_value_cents
