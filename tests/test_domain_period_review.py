"""A closed month afterwards: the audit, the late changes and the review."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import movement_reversal, movements, period_review, periods
from tarekeep.domain.audit_check import verify
from tarekeep.domain.container_types import change_rate, create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError, RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
JAN_END = date(2026, 1, 31)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """A keg registered and ready to be issued into January."""
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="KEG50",
            name="Fifty litre keg",
            tracking=Tracking.SERIAL,
            deposit_cents=3000,
            effective_from=JANUARY,
        )
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        register(
            connection,
            clock,
            actor=supervisor,
            serial="K-1",
            type_reference="KEG50",
            acquired_on=JANUARY,
        )
    return database


def _issue(depot: Database, clock: FixedClock, supervisor: Actor, day: date) -> None:
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=day,
            serials=("K-1",),
        )


def test_the_self_audit_reports_a_movement_inside_a_closed_period(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A row inside a close means the tool was bypassed; the audit says so."""
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    with depot.transaction() as connection:
        connection.execute(
            "INSERT INTO closed_periods (id, period_start, period_end, closed_at, closed_by) "
            "VALUES ('pdc-000001', '2026-01-01', '2026-01-31', '2026-02-01T00:00:00+00:00', ?)",
            (supervisor.id,),
        )
    with depot.transaction() as connection:
        report = verify(connection)
    finding = next(
        check for check in report.checks if check.name == "closed_periods_hold_no_movements"
    )
    assert not finding.passed
    assert "mov-000001" in finding.failures[0]


def test_the_self_audit_reports_cash_inside_a_closed_period(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """Cash dated inside a close changes a month that was already signed off."""
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    with depot.transaction() as connection:
        connection.execute(
            "INSERT INTO closed_periods (id, period_start, period_end, closed_at, closed_by) "
            "VALUES ('pdc-000002', '2026-01-01', '2026-01-31', '2026-02-01T00:00:00+00:00', ?)",
            (supervisor.id,),
        )
        connection.execute(
            "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, reference, "
            "note, recorded_at, recorded_by) VALUES ('set-000099', "
            "(SELECT id FROM parties WHERE code = 'ACME'), 'collected', 5000, '2026-01-20', "
            "NULL, NULL, '2026-02-02T00:00:00+00:00', ?)",
            (supervisor.id,),
        )
    with depot.transaction() as connection:
        report = verify(connection)
    finding = next(
        check for check in report.checks if check.name == "closed_periods_hold_no_settlements"
    )
    assert not finding.passed
    assert "set-000099" in finding.failures[0]


def test_changes_after_the_close_are_listed(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The report answers what changed in a month after its figures went out."""
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    with depot.transaction() as connection:
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END
        )
        assert period_review.post_close_changes(connection) == []
        periods.reopen(
            connection, clock, actor=supervisor, period_reference=closed.id, reason="late docket"
        )
    clock.advance(3600)
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1",),
        )
        changes = period_review.post_close_changes(connection, period_reference=closed.id)
    assert [change.movement_id for change in changes] == ["mov-000002"]
    assert changes[0].occurred_on == date(2026, 1, 20)
    assert changes[0].value_cents == 3000
    assert changes[0].actor_name == SIGNER


def test_a_review_says_what_the_month_holds(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    with depot.transaction() as connection:
        found = period_review.review(connection, period_start=JANUARY, period_end=JAN_END)
    assert found.movements == 1
    assert found.quantity == 1
    assert found.by_kind == {"issue": 1}
    assert found.statements == 0
    assert not found.is_closed
    assert not found.ready, "a month with no statement issued is not ready to close"


def test_a_review_is_ready_once_nothing_is_in_flight(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    with depot.transaction() as connection:
        connection.execute(
            "INSERT INTO statements (id, party_id, period_start, period_end, status, "
            "opening_value_cents, issued_value_cents, refunded_value_cents, "
            "forfeited_value_cents, closing_value_cents, generated_at, generated_by) "
            "SELECT 'stm-000001', id, '2026-01-01', '2026-01-31', 'issued', 0, 3000, 0, 0, 3000, "
            "'2026-02-01T00:00:00+00:00', ? FROM parties WHERE code = 'ACME'",
            (supervisor.id,),
        )
        found = period_review.review(connection, period_start=JANUARY, period_end=JAN_END)
        assert found.statements == 1
        assert found.parties == 1
        assert found.ready
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END
        )
        after = period_review.review(connection, period_start=JANUARY, period_end=JAN_END)
    assert after.is_closed
    assert after.closed_period_id == closed.id


def test_a_review_names_the_work_still_open(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        connection.execute(
            "INSERT INTO count_sessions (id, status, opened_at, opened_by) "
            "VALUES ('cnt-000001', 'open', '2026-01-10T00:00:00+00:00', ?)",
            (supervisor.id,),
        )
        found = period_review.review(connection, period_start=JANUARY, period_end=JAN_END)
    assert found.open_counts == 1
    assert not found.ready


def test_a_review_refuses_a_reversed_period(depot: Database) -> None:
    with pytest.raises(InputError) as caught:
        period_review.review(
            depot.connection, period_start=date(2026, 2, 1), period_end=date(2026, 1, 1)
        )
    assert caught.value.code == "period.out_of_order"


def test_the_review_command_prints_the_checklist(
    depot: Database,
    clock: FixedClock,
    supervisor: Actor,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "periods",
                "review",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "movements      1 (1 containers)" in output
    assert "state          open" in output
    assert "ready to close no" in output
    assert "issue" in output


def test_a_statement_goes_stale_when_a_late_movement_lands(
    depot: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    """The statement says one thing and the ledger another; the report says which."""
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "statements",
                "generate",
                "--party",
                "ACME",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
            ]
        )
        == 0
    )
    statement_id = capsys.readouterr().out.split()[1]
    assert entrypoint(["--db", str(depot.path), "statements", "show", statement_id]) == 0
    assert "current     yes" in capsys.readouterr().out
    clock.advance(3600)
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1",),
        )
    assert entrypoint(["--db", str(depot.path), "statements", "show", statement_id]) == 0
    output = capsys.readouterr().out
    assert "current     no" in output
    assert "1 movement(s), last recorded" in output


def test_superseding_a_current_statement_needs_force(
    depot: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    """A statement nothing has changed should not be replaced by accident."""
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    entrypoint(
        [
            "--db",
            str(depot.path),
            "--at",
            AT,
            "--actor",
            SIGNER,
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        ]
    )
    capsys.readouterr()
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "statements",
                "supersede",
                "stm-000001",
                "--reason",
                "habit",
            ]
        )
        == 1
    )
    captured = capsys.readouterr()
    assert "statement.current" in captured.err
    assert "--force" in captured.err


def test_the_stale_report_lists_what_needs_reissuing(
    depot: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    entrypoint(
        [
            "--db",
            str(depot.path),
            "--at",
            AT,
            "--actor",
            SIGNER,
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        ]
    )
    capsys.readouterr()
    assert entrypoint(["--db", str(depot.path), "statements", "stale"]) == 0
    assert "every issued statement still describes its period" in capsys.readouterr().out
    clock.advance(3600)
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1",),
        )
    assert entrypoint(["--db", str(depot.path), "statements", "stale"]) == 0
    output = capsys.readouterr().out
    assert "stm-000001" in output
    assert "1 statement(s) need reissuing" in output


def test_a_reversal_can_be_booked_in_the_open_month(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """January is reported; the correction belongs to February, not to January."""
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    with depot.transaction() as connection:
        periods.close(connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END)
    with depot.transaction() as connection, pytest.raises(RuleViolation) as caught:
        movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id="mov-000001",
            reason="docket was a duplicate",
        )
    assert caught.value.code == "period.closed"
    with depot.transaction() as connection:
        reversal = movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id="mov-000001",
            reason="docket was a duplicate",
            on=date(2026, 2, 2),
        )
    assert reversal.occurred_on == date(2026, 2, 2)
    assert reversal.reference == "reversal of mov-000001"


def test_a_late_return_is_valued_at_the_rate_its_lot_was_issued_at(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The deposit a return releases is the lot's rate, not today's price.

    A rate rise between the issue and the return would otherwise inflate the
    money a closed month reports as having changed after its figures went out.
    """
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    with depot.transaction() as connection:
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END
        )
        periods.reopen(
            connection, clock, actor=supervisor, period_reference=closed.id, reason="late docket"
        )
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference="KEG50",
            deposit_cents=4000,
            effective_from=date(2026, 1, 15),
        )
    clock.advance(3600)
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1",),
        )
        changes = period_review.post_close_changes(connection, period_reference=closed.id)
    assert [change.kind for change in changes] == ["return"]
    assert changes[0].value_cents == 3000
