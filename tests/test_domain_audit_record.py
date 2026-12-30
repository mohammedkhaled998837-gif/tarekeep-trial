"""The ledger's self-audit: the record-side invariants and what a broken one looks like."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import movement_reversal, movements, settlements
from tarekeep.domain.audit_check import verify
from tarekeep.domain.parties import create_party, require_party
from tarekeep.domain.payout_runs import pay_out, reverse_run
from tarekeep.spec.enums import PartyRole
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def test_a_statement_whose_totals_do_not_match_its_lines_is_a_finding(
    ledger: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A statement is a document someone reconciled against, so it must add up."""
    assert (
        entrypoint(
            [
                "--db",
                str(ledger.path),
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
    capsys.readouterr()
    assert entrypoint(["--db", str(ledger.path), "--at", AT, "db", "verify"]) == 0
    with ledger.transaction() as connection:
        connection.execute("UPDATE statements SET closing_value_cents = closing_value_cents + 500")
    assert entrypoint(["--db", str(ledger.path), "--at", AT, "db", "verify"]) == 1
    captured = capsys.readouterr()
    assert "FAIL" in captured.out
    assert "is not closing" in captured.out


def test_a_movement_without_its_audit_event_is_a_finding(
    ledger: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The ledger can add up while the record of who did it has a hole."""
    assert entrypoint(["--db", str(ledger.path), "--at", AT, "db", "verify"]) == 0
    capsys.readouterr()
    with ledger.transaction() as connection:
        connection.execute(
            "DELETE FROM audit_events WHERE entity_type = 'movement' AND entity_id = 'mov-000001'"
        )
    assert entrypoint(["--db", str(ledger.path), "--at", AT, "db", "verify"]) == 1
    captured = capsys.readouterr()
    assert "movement mov-000001" in captured.out
    assert "no signed audit event" in captured.out


def test_a_refund_past_what_was_paid_in_is_reported(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The guard refuses it through the tool; a hand-edited row has to be found."""
    with database.transaction() as connection:
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme",
            role=PartyRole.CUSTOMER,
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind="collected",
            amount_cents=1000,
            occurred_on=date(2026, 1, 5),
        )
        party_id = require_party(connection, "ACME").id
        connection.execute(
            "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, "
            "recorded_at, recorded_by) VALUES ('stl-000999', ?, 'refunded', 5000, "
            "'2026-01-06', '2026-01-06T00:00:00+00:00', ?)",
            (party_id, supervisor.id),
        )
    with database.transaction() as connection:
        report = verify(connection)
    finding = next(check for check in report.checks if check.name == "settlements_do_not_overdraw")
    assert not finding.passed
    assert "refund went past what was paid in" in finding.failures[0]


def test_a_correction_that_disagrees_with_its_receipt_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A reversal written by hand with another amount still nets to something.

    That something is a cash position nobody can explain, so the audit asks whether
    the correction mirrors the receipt it names.
    """
    with ledger.transaction() as connection:
        original = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=900,
            occurred_on=date(2026, 12, 2),
        )
        assert verify(connection).ok
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, reference, note,
                 recorded_at, recorded_by, reverses_settlement_id)
            SELECT 'stl-999999', party_id, 'refunded', amount_cents + 100, occurred_on,
                   'reversal of ' || id, 'typed by hand', recorded_at, recorded_by, id
            FROM settlements WHERE id = ?
            """,
            (original.id,),
        )

    report = verify(ledger.connection)
    failed = {check.name for check in report.checks if not check.passed}
    assert "settlement_reversals_match_their_originals" in failed


def test_a_settlement_written_around_the_tool_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """Cash with no signed event is the number an operator cannot explain."""
    with ledger.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=700,
            occurred_on=date(2026, 12, 3),
        )
        assert verify(connection).ok
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, reference, note,
                 recorded_at, recorded_by)
            SELECT 'stl-888888', party_id, 'collected', 900, occurred_on, NULL,
                   'typed straight into the file', recorded_at, recorded_by
            FROM settlements WHERE amount_cents = 700
            """
        )

    report = verify(ledger.connection)
    failed = {check.name for check in report.checks if not check.passed}
    assert "settlements_are_on_the_record" in failed


def test_a_correction_dated_before_its_receipt_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The tool refuses it; a ledger edited by hand can still hold it."""
    with ledger.transaction() as connection:
        original = settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=600,
            occurred_on=date(2026, 12, 5),
        )
        assert verify(connection).ok
        connection.execute(
            """
            INSERT INTO settlements
                (id, party_id, kind, amount_cents, occurred_on, reference, note,
                 recorded_at, recorded_by, reverses_settlement_id)
            SELECT 'stl-777777', party_id, 'refunded', amount_cents, '2026-12-01',
                   'reversal of ' || id, 'typed by hand', recorded_at, recorded_by, id
            FROM settlements WHERE id = ?
            """,
            (original.id,),
        )

    report = verify(ledger.connection)
    failed = {check.name for check in report.checks if not check.passed}
    assert "settlement_reversals_match_their_originals" in failed


def test_cash_that_disagrees_with_the_position_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The tool refuses a future date; a ledger edited by hand can still hold one."""
    with ledger.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=700,
            occurred_on=date(2026, 12, 3),
        )
        assert verify(connection).ok
        connection.execute(
            "UPDATE settlements SET occurred_on = '2027-01-05' WHERE amount_cents = 700"
        )

    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "cash_reads_the_same_way_twice")

    assert not found.passed
    assert "the position holds" in found.failures[0]


def test_a_run_whose_refunds_were_edited_afterwards_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The event says what went out; a refund added to the run afterwards contradicts it."""
    with ledger.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=12_000,
            occurred_on=date(2026, 12, 3),
        )
    with ledger.transaction() as connection:
        run = pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 4))
        assert run.total_cents == 1_500
        assert verify(connection).ok
        connection.execute(
            "UPDATE settlements SET amount_cents = amount_cents + 100 WHERE payout_run_id = ?",
            (run.id,),
        )

    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "payout_runs_add_up")

    assert not found.passed
    assert "carries" in found.failures[0]


def test_a_run_without_its_audit_event_is_a_finding(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute(
            """
            INSERT INTO payout_runs (id, opened_on, note, recorded_at, recorded_by)
            SELECT 'pay-999999', '2026-12-04', NULL, recorded_at, recorded_by
            FROM payout_runs UNION ALL
            SELECT 'pay-999999', '2026-12-04', NULL, '2026-12-04T09:00:00+00:00',
                   (SELECT id FROM actors LIMIT 1)
            WHERE NOT EXISTS (SELECT 1 FROM payout_runs)
            """
        )

    found = next(
        check for check in verify(ledger.connection).checks if check.name == "payout_runs_add_up"
    )

    assert not found.passed
    assert "no signed audit event" in found.failures[0]


def test_an_override_without_a_reason_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A movement let past a cap with no reason is a decision nobody can be held to."""
    with ledger.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=1,
        )
        assert verify(connection).ok
        connection.execute(
            "UPDATE movements SET over_cap_by = ? WHERE kind = 'issue'",
            (supervisor.id,),
        )

    found = next(
        check
        for check in verify(ledger.connection).checks
        if check.name == "cap_overrides_are_signed"
    )

    assert not found.passed
    assert "no reason" in found.failures[0]


def test_a_run_marked_reversed_with_a_refund_still_standing_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A run that says it was undone while a payment in it still stands is the worst of both."""
    with ledger.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=12_000,
            occurred_on=date(2026, 12, 3),
        )
    with ledger.transaction() as connection:
        run = pay_out(connection, clock, actor=supervisor, on=date(2026, 12, 4))
    with ledger.transaction() as connection:
        reverse_run(connection, clock, actor=supervisor, run_id=run.id, reason="wrong month")
        assert verify(connection).ok
        connection.execute(
            """
            DELETE FROM settlements
            WHERE reverses_settlement_id IN (
                SELECT id FROM settlements WHERE payout_run_id = ?
            )
            """,
            (run.id,),
        )

    found = next(
        check
        for check in verify(ledger.connection).checks
        if check.name == "reversed_runs_are_corrected"
    )

    assert not found.passed
    assert "still stand" in found.failures[0]


def test_a_correction_that_points_at_the_wrong_movement_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The column a report reads and the reference a person reads have to agree."""
    with ledger.transaction() as connection:
        original = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=1,
        )
        reversal = movement_reversal.reverse(
            connection, clock, actor=supervisor, movement_id=original.id, reason="wrong party"
        )
        assert verify(connection).ok
        connection.execute(
            "UPDATE movements SET reference = 'reversal of mov-999999' WHERE id = ?",
            (reversal.id,),
        )

    found = next(
        check
        for check in verify(ledger.connection).checks
        if check.name == "reversals_name_their_original"
    )

    assert not found.passed
    assert "its reference says" in found.failures[0]


def test_a_line_outside_the_month_its_statement_covers_is_a_finding(
    ledger: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A page covers one month; a line dated outside it is money on the wrong page."""
    assert (
        entrypoint(
            [
                "--db",
                str(ledger.path),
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
    capsys.readouterr()
    assert entrypoint(["--db", str(ledger.path), "--at", AT, "db", "verify"]) == 0
    with ledger.transaction() as connection:
        connection.execute("UPDATE statement_lines SET occurred_on = '2026-02-03'")
    assert entrypoint(["--db", str(ledger.path), "--at", AT, "db", "verify"]) == 1
    captured = capsys.readouterr()
    assert "statement_lines_stay_with_their_party" in captured.out
