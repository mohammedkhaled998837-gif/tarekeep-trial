"""The SQLite database handle: connection setup, migrations, transactions.

The connection runs with ``isolation_level=None`` so every write is an explicit
transaction. The outer transaction opens with ``BEGIN IMMEDIATE``, which takes
the write lock before the first read of a check-then-write rule, so two
operators cannot both see "available" and both issue the same container.
Nested calls join the outer transaction through a savepoint instead of
committing underneath it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from tarekeep.clock import Clock
from tarekeep.errors import StoreError
from tarekeep.store.migrations import apply_migrations

FILE_MODE = 0o600
BUSY_TIMEOUT_MS = 5000


class Database:
    """An open, migrated database file."""

    def __init__(self, path: Path, connection: sqlite3.Connection, clock: Clock) -> None:
        self.path = path
        self.connection = connection
        self._clock = clock
        self._depth = 0
        self._closed = False

    @classmethod
    def open(cls, path: Path | str, clock: Clock) -> Database:
        """Open (or create) a database, tighten its permissions and migrate it."""
        target = Path(path).expanduser().resolve()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StoreError(
                f"cannot create the database directory {target.parent}",
                code="store.unavailable",
                path=str(target.parent),
                reason=str(exc),
            ) from exc
        existed = target.exists()
        try:
            connection = sqlite3.connect(str(target), isolation_level=None)
        except sqlite3.Error as exc:
            raise StoreError(
                f"cannot open the database at {target}",
                code="store.unavailable",
                path=str(target),
                reason=str(exc),
            ) from exc
        connection.row_factory = sqlite3.Row
        _configure(connection)
        if not existed:
            target.chmod(FILE_MODE)
        database = cls(target, connection, clock)
        database.migrate()
        return database

    def migrate(self) -> list[int]:
        """Bring the schema up to this build and report what was applied."""
        with self.transaction() as connection:
            return apply_migrations(connection, self._clock)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block in one transaction, joining an outer one if it exists."""
        if self._depth > 0:
            self._depth += 1
            savepoint = f"nested_{self._depth}"
            self.connection.execute(f"SAVEPOINT {savepoint}")
            try:
                yield self.connection
            except BaseException:
                self.connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                self.connection.execute(f"RELEASE SAVEPOINT {savepoint}")
                raise
            else:
                self.connection.execute(f"RELEASE SAVEPOINT {savepoint}")
            finally:
                self._depth -= 1
            return
        self.connection.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield self.connection
        except BaseException:
            self.connection.execute("ROLLBACK")
            raise
        else:
            self.connection.execute("COMMIT")
        finally:
            self._depth = 0

    def close(self) -> None:
        """Close the connection, flushing the write-ahead log. Safe to repeat.

        A connection with a transaction still open is left alone: closing it
        would discard work the caller may not have finished writing.
        """
        if self._closed:
            return
        if not self.connection.in_transaction:
            self.connection.close()
            self._closed = True

    def __enter__(self) -> Database:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _configure(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = FULL")
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
