"""Schema migration behaviour."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tarekeep.clock import FixedClock
from tarekeep.errors import StoreError
from tarekeep.store import Database
from tarekeep.store.migrations import (
    MIGRATIONS,
    Migration,
    applied_versions,
    apply_migrations,
    require_unchanged,
    validate_chain,
)


def test_every_migration_is_named_and_carries_statements() -> None:
    for migration in MIGRATIONS:
        assert migration.name
        assert migration.statements


def test_chain_is_contiguous() -> None:
    validate_chain(MIGRATIONS)


@pytest.mark.parametrize(
    "versions",
    [
        (2, 3),
        (1, 1),
        (1, 3),
        (1, 2, 2),
    ],
)
def test_chain_rejects_gaps_duplicates_and_misordering(versions: tuple[int, ...]) -> None:
    chain = tuple(Migration(version, "step", ()) for version in versions)
    with pytest.raises(StoreError) as caught:
        validate_chain(chain)
    assert caught.value.code == "store.bad_migration_chain"


def test_fresh_database_records_every_migration(database: Database) -> None:
    assert applied_versions(database.connection) == [migration.version for migration in MIGRATIONS]


def test_reopening_applies_nothing_new(db_path: Path, clock: FixedClock) -> None:
    first = Database.open(db_path, clock)
    first.close()
    second = Database.open(db_path, clock)
    try:
        assert second.migrate() == []
        expected = [migration.version for migration in MIGRATIONS]
        assert applied_versions(second.connection) == expected
    finally:
        second.close()


def test_database_from_a_newer_build_is_refused(db_path: Path, clock: FixedClock) -> None:
    database = Database.open(db_path, clock)
    database.connection.execute(
        "INSERT INTO schema_migrations (version, name, applied_at) "
        "VALUES (99, 'future', '2026-12-27T09:00:00+00:00')"
    )
    database.close()
    with pytest.raises(StoreError) as caught:
        Database.open(db_path, clock)
    assert caught.value.code == "store.schema_ahead"
    assert caught.value.details["versions"] == [99]


def test_failed_migration_leaves_no_partial_schema(tmp_path: Path, clock: FixedClock) -> None:
    connection = sqlite3.connect(str(tmp_path / "broken.sqlite"), isolation_level=None)
    broken = (
        Migration(1, "first", ("CREATE TABLE keepsakes (id TEXT PRIMARY KEY)",)),
        Migration(2, "broken", ("CREATE TABLE other (id TEXT PRIMARY KEY)", "NOT VALID SQL")),
    )
    with pytest.raises(StoreError) as caught:
        apply_migrations(connection, clock, broken)
    assert caught.value.code == "store.migration_failed"
    assert caught.value.details["version"] == 2
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    tables = {row[0] for row in rows}
    assert "keepsakes" in tables
    assert "other" not in tables
    connection.close()


def test_a_migration_checksums_its_own_statements() -> None:
    """Two versions of the same migration text must not fingerprint the same."""
    first = Migration(version=1, name="a", statements=("CREATE TABLE t (id TEXT)",))
    second = Migration(version=1, name="a", statements=("CREATE TABLE t (id TEXT, n INT)",))
    assert first.checksum != second.checksum
    assert len(first.checksum) == 64


def test_the_applied_checksum_is_recorded_with_the_version(
    clock: FixedClock, tmp_path: Path
) -> None:
    database = Database.open(tmp_path / "ledger.sqlite", clock)
    try:
        rows = database.connection.execute(
            "SELECT version, checksum FROM schema_migrations ORDER BY version"
        ).fetchall()
        assert [int(row["version"]) for row in rows] == [m.version for m in MIGRATIONS]
        assert [str(row["checksum"]) for row in rows] == [m.checksum for m in MIGRATIONS]
    finally:
        database.close()


def test_editing_an_applied_migration_is_refused(clock: FixedClock, tmp_path: Path) -> None:
    """The whole point: a database at version N whose migration text changed."""
    database = Database.open(tmp_path / "ledger.sqlite", clock)
    try:
        edited = tuple(
            Migration(
                version=migration.version,
                name=migration.name,
                statements=migration.statements
                + (("CREATE TABLE smuggled (id TEXT)",) if migration.version == 1 else ()),
            )
            for migration in MIGRATIONS
        )
        with pytest.raises(StoreError) as raised:
            apply_migrations(database.connection, clock, edited)
        assert raised.value.code == "store.migration_changed"
        assert raised.value.details["version"] == 1
    finally:
        database.close()


def test_a_ledger_written_before_checksums_is_adopted_not_refused(
    clock: FixedClock, tmp_path: Path
) -> None:
    """An old registry has no checksum; refusing it would strand every existing ledger."""
    database = Database.open(tmp_path / "ledger.sqlite", clock)
    try:
        database.connection.execute("UPDATE schema_migrations SET checksum = NULL")
        require_unchanged(database.connection)
        rows = database.connection.execute(
            "SELECT checksum FROM schema_migrations ORDER BY version"
        ).fetchall()
        assert all(row["checksum"] for row in rows)
    finally:
        database.close()
