"""Counts through the command line: the session, the sheet and the payloads."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import count_posting, counts, movements, periods
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, ContainerType, Party
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
COUNT_DAY = date(2026, 2, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def site(database: Database, clock: FixedClock, supervisor: Actor) -> ContainerType:
    """A pooled type with 100 crates on the operator's site."""
    with database.transaction() as connection:
        crate = create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        connection.execute(
            "INSERT INTO pool_balances (type_id, party_id, quantity) VALUES (?, NULL, 100)",
            (crate.id,),
        )
    return crate


@pytest.fixture
def customer_holding(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> Party:
    """A customer holding 40 crates, issued at 5.00 each."""
    with database.transaction() as connection:
        customer = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=40,
        )
    return customer


def test_counting_a_type_that_is_not_in_the_session_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, site: ContainerType
) -> None:
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="TRAY",
            name="Tray",
            tracking=Tracking.POOLED,
            deposit_cents=200,
            effective_from=JANUARY,
        )
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        with pytest.raises(RuleViolation) as caught:
            counts.record(
                connection,
                actor=supervisor,
                session_id=session.id,
                type_reference="TRAY",
                counted=1,
            )
    assert caught.value.code == "count.type_not_counted"


def _run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, *args])


@pytest.fixture
def cli_ready(tmp_path: Path) -> Path:
    ledger = tmp_path / "ledger.sqlite"
    assert _run(ledger, "actors", "add", SIGNER, "--role", "supervisor") == 0
    assert (
        _run(ledger, "--actor", SIGNER, "actors", "add", "Rami Halim", "--role", "supervisor") == 0
    )
    assert _run(ledger, "--actor", SIGNER, "parties", "add", "acme", "Acme North") == 0
    assert (
        _run(
            ledger,
            "--actor",
            SIGNER,
            "types",
            "add",
            "CRATE",
            "Bakery crate",
            "--tracking",
            "pooled",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert (
        _run(
            ledger,
            "--actor",
            SIGNER,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-01-01",
        )
        == 0
    )
    return ledger


def test_count_commands_end_to_end(cli_ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(cli_ready, "--actor", SIGNER, "counts", "open", "--type", "CRATE") == 0
    opened = capsys.readouterr().out
    assert "cnt-000001" in opened
    assert "100" in opened
    assert (
        _run(
            cli_ready,
            "--actor",
            SIGNER,
            "counts",
            "record",
            "cnt-000001",
            "--type",
            "CRATE",
            "--counted",
            "97",
        )
        == 0
    )
    assert "97" in capsys.readouterr().out
    assert _run(cli_ready, "--actor", SIGNER, "counts", "close", "cnt-000001") == 0
    assert "closed" in capsys.readouterr().out
    assert _run(cli_ready, "--actor", "Rami Halim", "counts", "post", "cnt-000001") == 0
    assert "movement" in capsys.readouterr().out
    assert _run(cli_ready, "reports", "pool") == 0
    assert "97" in capsys.readouterr().out


def test_count_json_payload(cli_ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _run(cli_ready, "--actor", SIGNER, "counts", "open", "--type", "CRATE")
    capsys.readouterr()
    assert _run(cli_ready, "--json", "counts", "show", "cnt-000001") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["session"]["status"] == "open"
    assert payload["session"]["lines"][0]["expected_quantity"] == 100


def test_count_list_shows_open_sessions(
    cli_ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(cli_ready, "--actor", SIGNER, "counts", "open", "--type", "CRATE")
    capsys.readouterr()
    assert _run(cli_ready, "counts", "list") == 0
    assert "cnt-000001" in capsys.readouterr().out


def test_a_count_cannot_be_posted_into_a_closed_period(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    second_supervisor: Actor,
    site: ContainerType,
) -> None:
    """The guard sits on the movement, so a variance cannot slip into a closed month."""
    with database.transaction() as connection:
        periods.close(
            connection,
            clock,
            actor=supervisor,
            period_start=COUNT_DAY.replace(day=1),
            period_end=COUNT_DAY.replace(day=28),
        )
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        counts.record(
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=98
        )
        counts.close_session(connection, clock, actor=supervisor, session_id=session.id)
        with pytest.raises(RuleViolation) as caught:
            count_posting.post(
                connection, clock, actor=second_supervisor, session_id=session.id, on=COUNT_DAY
            )
    assert caught.value.code == "period.closed"


def test_a_count_sheet_can_be_imported_in_one_go(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    site: ContainerType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A paper count is typed back in one file, not one type at a time."""
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
    sheet = tmp_path / "count.csv"
    sheet.write_text("type,counted\nCRATE,98\n", encoding="utf-8")
    capsys.readouterr()
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "counts",
                "import",
                session.id,
                str(sheet),
            ]
        )
        == 0
    )
    assert "recorded 1" in capsys.readouterr().out
    with database.transaction() as connection:
        found = counts.find(connection, session.id)
    assert found.lines[0].counted_quantity == 98


def test_an_imported_count_row_outside_the_session_is_refused(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    site: ContainerType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with database.transaction() as connection:
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
    sheet = tmp_path / "count.csv"
    sheet.write_text("type,counted\nCRATE,98\nKEG50,5\n", encoding="utf-8")
    capsys.readouterr()
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "counts",
                "import",
                session.id,
                str(sheet),
            ]
        )
        == 1
    )
    output = capsys.readouterr().out
    assert "recorded 0" in output
    assert "line 3" in output
    sheet.write_text("type,counted\nCRATE,98\n", encoding="utf-8")
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "counts",
                "import",
                session.id,
                str(sheet),
            ]
        )
        == 0
    )
    assert "recorded 1" in capsys.readouterr().out


def test_a_count_of_a_retired_type_is_refused_like_an_issue(
    cli_ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A retired type takes no stock, on the count door as much as on the movement door."""
    assert _run(cli_ready, "--actor", SIGNER, "types", "retire", "CRATE") == 0
    capsys.readouterr()
    assert _run(cli_ready, "--actor", SIGNER, "counts", "open", "--type", "CRATE") != 0
    assert "type.inactive" in capsys.readouterr().err
