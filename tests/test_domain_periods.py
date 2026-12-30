"""Closing a month, reopening it, and what the ledger refuses afterwards."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import movements, periods
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError, NotFoundError, RuleViolation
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


def test_a_closed_period_refuses_a_movement_inside_it(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        periods.close(
            connection,
            clock,
            actor=supervisor,
            period_start=JANUARY,
            period_end=JAN_END,
        )
    with pytest.raises(RuleViolation) as caught:
        _issue(depot, clock, supervisor, date(2026, 1, 5))
    assert caught.value.code == "period.closed"
    assert caught.value.details["day"] == "2026-01-05"


def test_a_movement_after_the_close_still_lands(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        periods.close(connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END)
    _issue(depot, clock, supervisor, date(2026, 2, 3))
    with depot.transaction() as connection:
        assert connection.execute("SELECT count(*) FROM movements").fetchone()[0] == 1


def test_a_reopen_lets_the_month_be_corrected(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END
        )
    with depot.transaction() as connection:
        periods.reopen(
            connection,
            clock,
            actor=supervisor,
            period_reference=closed.id,
            reason="January invoice was entered twice",
        )
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    with depot.transaction() as connection:
        lifted = periods.require(connection, closed.id)
        assert lifted.is_open
        assert lifted.reopen_reason == "January invoice was entered twice"
        assert connection.execute("SELECT count(*) FROM audit_events").fetchone()[0] >= 2


def test_overlapping_closes_are_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        periods.close(connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END)
        with pytest.raises(RuleViolation) as caught:
            periods.close(
                connection,
                clock,
                actor=supervisor,
                period_start=date(2026, 1, 20),
                period_end=date(2026, 2, 20),
            )
    assert caught.value.code == "period.already_closed"


def test_a_reversed_period_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection, pytest.raises(InputError) as caught:
        periods.close(
            connection,
            clock,
            actor=supervisor,
            period_start=date(2026, 2, 1),
            period_end=JANUARY,
        )
    assert caught.value.code == "period.out_of_order"


def test_an_operator_may_not_close_a_period(
    depot: Database, clock: FixedClock, operator: Actor
) -> None:
    with depot.transaction() as connection, pytest.raises(RuleViolation) as caught:
        periods.close(connection, clock, actor=operator, period_start=JANUARY, period_end=JAN_END)
    assert caught.value.code == "actor.not_permitted"


def test_a_reopen_needs_a_reason(depot: Database, clock: FixedClock, supervisor: Actor) -> None:
    with depot.transaction() as connection:
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END
        )
    with depot.transaction() as connection, pytest.raises(InputError) as caught:
        periods.reopen(
            connection, clock, actor=supervisor, period_reference=closed.id, reason="   "
        )
    assert caught.value.code == "period.missing_reason"


def test_reopening_twice_is_refused(depot: Database, clock: FixedClock, supervisor: Actor) -> None:
    with depot.transaction() as connection:
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END
        )
    with depot.transaction() as connection:
        periods.reopen(
            connection, clock, actor=supervisor, period_reference=closed.id, reason="typo"
        )
        with pytest.raises(RuleViolation) as caught:
            periods.reopen(
                connection, clock, actor=supervisor, period_reference=closed.id, reason="again"
            )
    assert caught.value.code == "period.already_open"


def test_an_unknown_period_is_not_found(depot: Database) -> None:
    with pytest.raises(NotFoundError) as caught:
        periods.require(depot.connection, "pdc-000999")
    assert caught.value.code == "period.not_found"


def test_the_listing_hides_reopened_periods_unless_asked(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END
        )
        periods.reopen(
            connection, clock, actor=supervisor, period_reference=closed.id, reason="fix"
        )
        assert periods.listing(connection, include_open=False) == []
        assert [period.id for period in periods.listing(connection)] == [closed.id]


def test_the_close_command_reports_the_period(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(ledger), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    capsys.readouterr()
    assert (
        entrypoint(
            [
                "--db",
                str(ledger),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "periods",
                "close",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
                "--note",
                "January reported",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "period         2026-01-01 to 2026-01-31" in output
    assert "state          closed" in output
    assert "January reported" in output
    assert entrypoint(["--db", str(ledger), "periods", "list"]) == 0
    assert "pdc-000001" in capsys.readouterr().out


def test_closing_a_covered_period_fails_the_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "ledger.sqlite"
    entrypoint(["--db", str(ledger), "actors", "add", SIGNER, "--role", "supervisor"])
    for _ in range(1):
        entrypoint(
            [
                "--db",
                str(ledger),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "periods",
                "close",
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
                str(ledger),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "periods",
                "close",
                "--from",
                "2026-01-15",
                "--to",
                "2026-02-15",
            ]
        )
        == 1
    )
    assert "period.already_closed" in capsys.readouterr().err


def test_the_period_list_has_a_json_payload(
    depot: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    with depot.transaction() as connection:
        periods.close(connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END)
    assert entrypoint(["--db", str(depot.path), "--json", "periods", "list"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["periods"][0]["period_start"] == "2026-01-01"
    assert payload["periods"][0]["reopened_at"] is None


def test_the_reopen_and_show_commands_work_from_the_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "ledger.sqlite"
    entrypoint(["--db", str(ledger), "actors", "add", SIGNER, "--role", "supervisor"])
    entrypoint(
        [
            "--db",
            str(ledger),
            "--at",
            AT,
            "--actor",
            SIGNER,
            "periods",
            "close",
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
                str(ledger),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "periods",
                "reopen",
                "pdc-000001",
                "--reason",
                "January invoice was entered twice",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "state          reopened" in output
    assert "reason         January invoice was entered twice" in output
    assert entrypoint(["--db", str(ledger), "periods", "show", "pdc-000001"]) == 0
    assert "reopened" in capsys.readouterr().out
    assert entrypoint(["--db", str(ledger), "periods", "list", "--all"]) == 0
    assert "pdc-000001" in capsys.readouterr().out
    assert entrypoint(["--db", str(ledger), "periods", "list"]) == 0
    assert capsys.readouterr().out.strip() == "(nothing to show)"


def test_an_overlong_note_is_refused(depot: Database, clock: FixedClock, supervisor: Actor) -> None:
    with depot.transaction() as connection, pytest.raises(InputError) as caught:
        periods.close(
            connection,
            clock,
            actor=supervisor,
            period_start=JANUARY,
            period_end=JAN_END,
            note="x" * 600,
        )
    assert caught.value.code == "input.text_too_long"


def test_the_changes_command_reports_the_late_movements(
    depot: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    _issue(depot, clock, supervisor, date(2026, 1, 5))
    with depot.transaction() as connection:
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END
        )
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
    assert entrypoint(["--db", str(depot.path), "periods", "changes", "--period", closed.id]) == 0
    output = capsys.readouterr().out
    assert "mov-000002" in output
    assert "1 movement(s) landed after the close" in output
    assert (
        entrypoint(["--db", str(depot.path), "periods", "changes", "--period", "pdc-000404"]) == 2
    )
    assert "period.not_found" in capsys.readouterr().err


def test_the_period_list_can_be_written_to_a_spreadsheet(
    depot: Database,
    clock: FixedClock,
    supervisor: Actor,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The auditor asks for the closed months as a file, not as a screen."""
    with depot.transaction() as connection:
        periods.close(connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END)
    target = tmp_path / "periods.csv"
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "periods",
                "list",
                "--out",
                str(target),
            ]
        )
        == 0
    )
    capsys.readouterr()
    written = target.read_text().splitlines()
    assert written[0] == "id,from,to,state,note"
    assert written[1].startswith("pdc-")
