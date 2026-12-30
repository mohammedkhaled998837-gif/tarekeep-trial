"""Database handle: permissions, transaction boundaries and nesting."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from tarekeep.clock import FixedClock
from tarekeep.errors import StoreError
from tarekeep.store import Database
from tarekeep.store.database import FILE_MODE


def test_database_file_is_private(database: Database) -> None:
    if os.name != "nt":  # Windows keeps access in lists, not in mode bits
        assert database.path.stat().st_mode & 0o777 == FILE_MODE


def test_open_refuses_an_unusable_path(tmp_path: Path, clock: FixedClock) -> None:
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("occupied")
    with pytest.raises(StoreError) as caught:
        Database.open(blocked / "ledger.sqlite", clock)
    assert caught.value.code == "store.unavailable"


def test_foreign_keys_are_enforced(database: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        database.connection.execute(
            "INSERT INTO parties (id, code, name, role, created_at, created_by) "
            "VALUES ('pty-000001', 'ACME', 'Acme', 'customer', "
            "'2026-12-27T09:00:00+00:00', 'act-000404')"
        )


def test_transaction_commits(database: Database) -> None:
    with database.transaction() as connection:
        connection.execute("INSERT INTO sequences (prefix, next_value) VALUES ('act', 1)")
    assert database.connection.execute("SELECT count(*) FROM sequences").fetchone()[0] == 1


def test_transaction_rolls_back_on_error(database: Database) -> None:
    with pytest.raises(RuntimeError), database.transaction() as connection:
        connection.execute("INSERT INTO sequences (prefix, next_value) VALUES ('act', 1)")
        raise RuntimeError("operator interrupted")
    assert database.connection.execute("SELECT count(*) FROM sequences").fetchone()[0] == 0


def test_nested_transaction_rolls_back_only_its_own_work(database: Database) -> None:
    with database.transaction() as outer:
        outer.execute("INSERT INTO sequences (prefix, next_value) VALUES ('act', 1)")
        with pytest.raises(RuntimeError), database.transaction() as inner:
            inner.execute("INSERT INTO sequences (prefix, next_value) VALUES ('pty', 1)")
            raise RuntimeError("inner refused")
        outer.execute("INSERT INTO sequences (prefix, next_value) VALUES ('cty', 1)")
    prefixes = {
        row[0] for row in database.connection.execute("SELECT prefix FROM sequences").fetchall()
    }
    assert prefixes == {"act", "cty"}


def test_nested_transaction_that_succeeds_keeps_both_changes(database: Database) -> None:
    with database.transaction() as outer:
        outer.execute("INSERT INTO sequences (prefix, next_value) VALUES ('act', 1)")
        with database.transaction() as inner:
            inner.execute("INSERT INTO sequences (prefix, next_value) VALUES ('pty', 1)")
    assert database.connection.execute("SELECT count(*) FROM sequences").fetchone()[0] == 2


def test_close_waits_for_an_open_transaction(database: Database) -> None:
    database.connection.execute("BEGIN IMMEDIATE")
    database.close()
    assert database.connection.execute("SELECT 1").fetchone()[0] == 1
    database.connection.execute("ROLLBACK")
    database.close()
