"""Paying the refundable money out as one run.

A run is a money write, so the tests are about what it refuses as much as what it does:
a dry run writes nothing, a party is paid once, and the ledger is the number it pays.
"""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import settlements
from tarekeep.domain.parties import create_party
from tarekeep.domain.payout_runs import pay_out, reverse_run, runs
from tarekeep.domain.settlement_queries import cash_held_as_of
from tarekeep.errors import NotFoundError, RuleViolation
from tarekeep.spec.enums import PartyRole
from tarekeep.spec.models import Actor
from tarekeep.store import Database


@pytest.fixture
def paid_ahead(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """Two customers paid deposit they never took stock against."""
    with database.transaction() as connection:
        for code, cents in (("ACME", 8000), ("BORE", 1500)):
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
                party_reference=code,
                kind=settlements.COLLECTED,
                amount_cents=cents,
                occurred_on=date(2026, 11, 3),
            )
    return database


def test_a_run_pays_every_party_and_records_one_total(
    paid_ahead: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with paid_ahead.transaction() as connection:
        run = pay_out(
            connection,
            clock,
            actor=supervisor,
            on=date(2026, 12, 20),
            note="December run",
        )

    assert run.party_count == 2
    assert run.total_cents == 9500
    assert run.opened_on == date(2026, 12, 20)
    assert cash_held_as_of(paid_ahead.connection, on=date(2026, 12, 20)) == 0


def test_the_run_is_readable_afterwards(
    paid_ahead: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with paid_ahead.transaction() as connection:
        pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 20), note="December run")

    recorded = runs(paid_ahead.connection)

    assert len(recorded) == 1
    run_id, opened_on, note, parties_paid, total, reversed_run = recorded[0]
    assert reversed_run is False
    assert run_id.startswith("pay-")
    assert opened_on == date(2026, 12, 20)
    assert note == "December run"
    assert parties_paid == 2
    assert total == 9500


def test_a_second_run_finds_nothing_left_to_pay(
    paid_ahead: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The ledger is the number the run pays, so paying twice pays nothing the second time."""
    with paid_ahead.transaction() as connection:
        pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 20))
    with paid_ahead.transaction() as connection:
        second = pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 21))

    assert second.party_count == 0
    assert second.total_cents == 0
    assert cash_held_as_of(paid_ahead.connection, on=date(2026, 12, 21)) == 0


def test_the_threshold_keeps_the_small_refunds_out_of_the_run(
    paid_ahead: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with paid_ahead.transaction() as connection:
        run = pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 20), min_cents=2000)

    assert run.party_count == 1
    assert run.total_cents == 8000


def test_the_refunds_carry_the_run_identifier(
    paid_ahead: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with paid_ahead.transaction() as connection:
        run = pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 20))

    rows = paid_ahead.connection.execute(
        "SELECT reference, payout_run_id, kind FROM settlements WHERE payout_run_id IS NOT NULL"
    ).fetchall()

    assert len(rows) == 2
    assert all(row["reference"] == run.id for row in rows)
    assert all(row["kind"] == settlements.REFUNDED for row in rows)


def test_reversing_a_run_corrects_every_refund_in_it(
    paid_ahead: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A list can be wrong; undoing it must put the cash back where it started."""
    with paid_ahead.transaction() as connection:
        run = pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 20))
    with paid_ahead.transaction() as connection:
        corrected, reversed_cents = reverse_run(
            connection,
            clock,
            actor=supervisor,
            run_id=run.id,
            reason="wrong month",
            on=date(2026, 12, 21),
        )

    assert corrected == run.id
    assert reversed_cents == 9500
    assert cash_held_as_of(paid_ahead.connection, on=date(2026, 12, 21)) == 9500
    corrections = paid_ahead.connection.execute(
        "SELECT count(*) FROM settlements WHERE reverses_settlement_id IS NOT NULL"
    ).fetchone()[0]
    assert corrections == 2


def test_a_run_can_only_be_reversed_once(
    paid_ahead: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with paid_ahead.transaction() as connection:
        run = pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 20))
    with paid_ahead.transaction() as connection:
        reverse_run(connection, clock, actor=supervisor, run_id=run.id, reason="wrong month")
    with pytest.raises(RuleViolation), paid_ahead.transaction() as connection:
        reverse_run(connection, clock, actor=supervisor, run_id=run.id, reason="again")


def test_an_unknown_run_is_refused(
    paid_ahead: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with pytest.raises(NotFoundError), paid_ahead.transaction() as connection:
        reverse_run(
            connection, clock, actor=supervisor, run_id="pay-999999", reason="nothing there"
        )
