"""Backups, restores and the party export."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import backup, imports, movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.export import party_document
from tarekeep.domain.parties import create_party
from tarekeep.errors import ConflictError, InputError, StoreError
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, Party
from tarekeep.store import Database
from tarekeep.store.migrations import MIGRATIONS

JANUARY = date(2026, 1, 1)


@pytest.fixture
def populated(database: Database, clock: FixedClock, supervisor: Actor) -> Party:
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
        customer = create_party(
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
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
    return customer


def test_backup_writes_a_verified_private_copy(database: Database, tmp_path: Path) -> None:
    (tmp_path / "backups").mkdir()
    destination = tmp_path / "backups" / "monday.sqlite"
    info = backup.create(database.connection, destination=destination)
    assert info.path == destination.resolve()
    assert info.integrity == "ok"
    assert info.schema_version == MIGRATIONS[-1].version
    assert info.size_bytes > 0
    if os.name != "nt":  # Windows keeps access in lists, not in mode bits
        assert destination.stat().st_mode & 0o777 == 0o600


def test_backup_refuses_to_overwrite(database: Database, tmp_path: Path) -> None:
    destination = tmp_path / "monday.sqlite"
    backup.create(database.connection, destination=destination)
    with pytest.raises(ConflictError) as caught:
        backup.create(database.connection, destination=destination)
    assert caught.value.code == "backup.destination_exists"


def test_verify_refuses_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(InputError) as caught:
        backup.verify(tmp_path / "nothing.sqlite")
    assert caught.value.code == "backup.missing"


def test_verify_refuses_a_file_that_is_not_a_ledger(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("not a database", encoding="utf-8")
    with pytest.raises(StoreError) as caught:
        backup.verify(path)
    assert caught.value.code == "backup.unreadable"


def test_a_restored_copy_holds_the_same_rows(
    database: Database, populated: Party, clock: FixedClock, tmp_path: Path
) -> None:
    source = tmp_path / "monday.sqlite"
    backup.create(database.connection, destination=source)
    restored_path = tmp_path / "tuesday.sqlite"
    info = backup.restore(source, destination=restored_path)
    assert info.integrity == "ok"
    if os.name != "nt":  # Windows keeps access in lists, not in mode bits
        assert restored_path.stat().st_mode & 0o777 == 0o600
    restored = Database.open(restored_path, clock)
    try:
        rows = restored.connection.execute("SELECT count(*) FROM movements").fetchone()[0]
        parties = restored.connection.execute("SELECT code FROM parties").fetchall()
    finally:
        restored.close()
    assert rows == 1
    assert [row[0] for row in parties] == ["ACME"]


def test_restore_refuses_to_overwrite(database: Database, tmp_path: Path) -> None:
    source = tmp_path / "monday.sqlite"
    backup.create(database.connection, destination=source)
    with pytest.raises(ConflictError) as caught:
        backup.restore(source, destination=source)
    assert caught.value.code == "backup.destination_exists"


def test_party_export_carries_everything(database: Database, populated: Party) -> None:
    document = party_document(database.connection, party_reference="acme")
    assert document["party"]["code"] == "ACME"
    assert len(document["holdings"]) == 1
    assert document["holdings"][0]["quantity_outstanding"] == 1
    # The day the party took the lot on decides when it leaves the write-off
    # window, so an export that drops it cannot be used to reconstruct the ledger.
    assert document["holdings"][0]["acquired_on"] == "2026-01-01"
    assert len(document["movements"]) == 1
    assert document["movements"][0]["kind"] == "issue"
    assert document["statements"] == []
    assert json.dumps(document)  # the document is serialisable as it stands


def test_ledger_commands_through_the_cli(
    database: Database, populated: Party, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "ledger.sqlite"
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                "2026-12-27T09:00:00+00:00",
                "ledger",
                "backup",
                str(ledger),
            ]
        )
        == 0
    )
    assert "integrity  ok" in capsys.readouterr().out
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                "2026-12-27T09:00:00+00:00",
                "ledger",
                "verify",
                str(ledger),
            ]
        )
        == 0
    )
    assert "schema" in capsys.readouterr().out
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                "2026-12-27T09:00:00+00:00",
                "ledger",
                "export-party",
                "ACME",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["party"]["code"] == "ACME"


def test_export_to_a_file_writes_it(
    database: Database, populated: Party, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "acme.json"
    assert (
        entrypoint(
            [
                "--db",
                str(database.path),
                "--at",
                "2026-12-27T09:00:00+00:00",
                "ledger",
                "export-party",
                "ACME",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert "wrote" in capsys.readouterr().out
    assert out.exists()
    assert json.loads(out.read_text(encoding="utf-8"))["party"]["code"] == "ACME"


def test_import_parties_reports_bad_rows_and_accepts_a_corrected_file(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    rows = [
        {"code": "acme", "name": "Acme", "role": "customer"},
        {"code": "1bad", "name": "Broken", "role": "customer"},
        {"code": "haul", "name": "Haul", "role": "carrier"},
    ]
    with database.transaction() as connection:
        outcome = imports.parties(connection, clock, actor=supervisor, rows=rows)
    assert outcome.rows == 3
    assert outcome.created == 0
    assert outcome.failed == 1
    assert outcome.errors[0].line == 3
    assert outcome.errors[0].code == "input.invalid_code"
    assert database.connection.execute("SELECT COUNT(*) FROM parties").fetchone()[0] == 0
    with database.transaction() as connection:
        retry = imports.parties(connection, clock, actor=supervisor, rows=rows[::2])
    assert retry.created == 2
    codes = [
        row[0] for row in database.connection.execute("SELECT code FROM parties ORDER BY code")
    ]
    assert codes == ["ACME", "HAUL"]


def test_import_requires_its_columns() -> None:
    with pytest.raises(InputError) as caught:
        imports.require_columns(["code"], imports.PARTY_COLUMNS, kind="party")
    assert caught.value.code == "import.missing_columns"
    assert caught.value.details["missing"] == ["name"]


def test_import_container_types_reports_bad_rows(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    rows = [
        {"code": "KEG50", "name": "Keg", "tracking": "serial", "deposit": "30.00"},
        {"code": "CRATE", "name": "Crate", "tracking": "pooled", "deposit": "5.005"},
        {"code": "TRAY", "name": "Tray", "tracking": "bulk", "deposit": "2.00"},
    ]
    with database.transaction() as connection:
        outcome = imports.container_types(
            connection,
            clock,
            actor=supervisor,
            rows=rows,
            effective_from=date(2026, 1, 1),
        )
    assert outcome.rows == 3
    assert outcome.created == 0
    assert [error.code for error in outcome.errors] == [
        "input.invalid_amount",
        "input.invalid_value",
    ]
    assert [error.line for error in outcome.errors] == [3, 4]
    assert database.connection.execute("SELECT COUNT(*) FROM container_types").fetchone()[0] == 0
    with database.transaction() as connection:
        retry = imports.container_types(
            connection, clock, actor=supervisor, rows=rows[:1], effective_from=date(2026, 1, 1)
        )
    assert retry.created == 1


def test_import_parties_refuses_a_blank_cell(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    rows = [{"code": "ACME", "name": "  ", "role": "customer"}]
    with database.transaction() as connection:
        outcome = imports.parties(connection, clock, actor=supervisor, rows=rows)
    assert outcome.created == 0
    assert outcome.errors[0].code == "import.blank_cell"


def test_import_parties_defaults_the_role_to_customer(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    rows = [{"code": "ACME", "name": "Acme"}]
    with database.transaction() as connection:
        outcome = imports.parties(connection, clock, actor=supervisor, rows=rows)
    assert outcome.created == 1
    row = database.connection.execute("SELECT role FROM parties WHERE code = 'ACME'").fetchone()
    assert row["role"] == "customer"


def test_export_includes_pooled_balances(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        connection.execute(
            "INSERT INTO pool_balances (type_id, party_id, quantity) "
            "SELECT id, (SELECT id FROM parties WHERE code = 'ACME'), 12 "
            "FROM container_types WHERE code = 'CRATE'"
        )
    document = party_document(database.connection, party_reference="ACME")
    assert document["pooled_balances"] == {"CRATE": 12}


def test_import_parties_refuses_an_unknown_role(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    rows = [{"code": "ACME", "name": "Acme", "role": "wholesaler"}]
    with database.transaction() as connection:
        outcome = imports.parties(connection, clock, actor=supervisor, rows=rows)
    assert outcome.errors[0].code == "input.invalid_value"


def test_a_corrupt_file_is_refused_with_its_integrity_report(tmp_path: Path) -> None:
    path = tmp_path / "half.sqlite"
    path.write_bytes(b"SQLite format 3\x00" + b"\x00" * 200)
    with pytest.raises(StoreError) as caught:
        backup.verify(path)
    assert caught.value.code in {"backup.corrupt", "backup.unreadable"}


def test_a_destination_in_a_missing_directory_is_refused(
    database: Database, tmp_path: Path
) -> None:
    """The tool creates no directory: a path it was handed is not a place to invent."""
    with pytest.raises(InputError) as caught:
        backup.create(database.connection, destination=tmp_path / "not-there" / "monday.sqlite")
    assert caught.value.code == "backup.no_directory"
    assert not (tmp_path / "not-there").exists()


def test_a_destination_that_is_not_a_plain_name_is_refused(
    database: Database, tmp_path: Path
) -> None:
    """A formatted string is not a file name, however it reached the command line."""
    repr_name = f"<{Database.__module__}.{Database.__qualname__} object at 0x7f9e7d992650>"
    with pytest.raises(InputError) as caught:
        backup.create(database.connection, destination=tmp_path / repr_name)
    assert caught.value.code == "backup.destination_outside"
    assert not any("object at" in child.name for child in tmp_path.iterdir())


def test_a_destination_that_climbs_out_is_refused(database: Database, tmp_path: Path) -> None:
    with pytest.raises(InputError) as caught:
        backup.create(database.connection, destination=Path("..") / "escape.sqlite")
    assert caught.value.code == "backup.destination_outside"
