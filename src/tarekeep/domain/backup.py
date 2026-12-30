"""Backups: a verified copy of the ledger, and what a copy must prove.

A backup is taken through SQLite's own backup API, which copies a consistent
snapshot even while the ledger is open. The copy is then opened and checked, so
a backup that reports success has been read back rather than assumed good.

Restores never write over a live ledger: they materialise a verified copy at a
new path and the operator swaps files, which keeps a bad restore from destroying
the only good copy.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from tarekeep.errors import ConflictError, InputError, StoreError
from tarekeep.store.migrations import applied_versions

FILE_MODE = 0o600


@dataclass(frozen=True)
class BackupInfo:
    """What a backup or restore produced, as measured from the file."""

    path: Path
    size_bytes: int
    integrity: str
    schema_version: int

    def payload(self) -> dict[str, object]:
        return {
            "path": str(self.path),
            "size_bytes": self.size_bytes,
            "integrity": self.integrity,
            "schema_version": self.schema_version,
        }


PLAIN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]*$")


def require_plain_destination(destination: Path) -> Path:
    """The backup destination as a plain file name in a directory that exists.

    A backup path is a name a person typed, in a directory that is already there.
    Three things are refused, and each of them is a way a path stops being a name:

    * a directory that does not exist, because creating it means accepting whatever
      string was handed over - a destination that is really a Python object repr
      then becomes a directory with that name and a database inside it;
    * a name that is not letters, digits, dots, dashes, underscores and spaces, which
      is what an object repr, a shell expansion or a copied stack trace looks like;
    * a path that climbs out with ``..``, which is a name pointing somewhere else.
    """
    asked = destination.expanduser()
    if any(part == ".." for part in asked.parts):
        raise InputError(
            "a backup destination may not climb out of its directory",
            code="backup.destination_outside",
            path=str(asked),
        )
    if not PLAIN_NAME.match(asked.name):
        raise InputError(
            "a backup destination is a plain file name, not a formatted string",
            code="backup.destination_outside",
            path=str(asked),
        )
    target = asked.resolve()
    if not target.parent.is_dir():
        raise InputError(
            "the directory for that backup does not exist",
            code="backup.no_directory",
            path=str(asked),
            directory=str(target.parent),
        )
    return target


def create(connection: sqlite3.Connection, *, destination: Path) -> BackupInfo:
    """Write a consistent copy of the ledger and check what was written."""
    target = require_plain_destination(destination)
    if target.exists():
        raise ConflictError(
            "the backup destination already exists",
            code="backup.destination_exists",
            path=str(target),
        )
    copy = sqlite3.connect(str(target))
    try:
        connection.backup(copy)
    except sqlite3.Error as error:
        raise StoreError(
            "the backup could not be written",
            code="backup.failed",
            path=str(target),
            reason=str(error),
        ) from error
    finally:
        copy.close()
    target.chmod(FILE_MODE)
    return verify(target)


def verify(source: Path) -> BackupInfo:
    """Open a copy read-only and report its integrity and schema version."""
    path = source.expanduser().resolve()
    if not path.exists():
        raise InputError(
            "there is no file at that path",
            code="backup.missing",
            path=str(path),
        )
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise StoreError(
            "the file could not be opened as a ledger",
            code="backup.unreadable",
            path=str(path),
            reason=str(error),
        ) from error
    try:
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        if integrity != "ok":
            raise StoreError(
                "the copy failed its integrity check",
                code="backup.corrupt",
                path=str(path),
                integrity=integrity,
            )
        versions = applied_versions(connection)
    except sqlite3.Error as error:
        raise StoreError(
            "the file is not a readable tarekeep ledger",
            code="backup.unreadable",
            path=str(path),
            reason=str(error),
        ) from error
    finally:
        connection.close()
    return BackupInfo(
        path=path,
        size_bytes=path.stat().st_size,
        integrity=integrity,
        schema_version=versions[-1] if versions else 0,
    )


def restore(source: Path, *, destination: Path) -> BackupInfo:
    """Materialise a verified copy of a backup at a new path."""
    target = destination.expanduser().resolve()
    if target.exists():
        raise ConflictError(
            "the restore destination already exists",
            code="backup.destination_exists",
            path=str(target),
        )
    checked = verify(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    reader = sqlite3.connect(f"file:{checked.path}?mode=ro", uri=True)
    writer = sqlite3.connect(str(target))
    try:
        reader.backup(writer)
    except sqlite3.Error as error:
        raise StoreError(
            "the copy could not be restored",
            code="backup.restore_failed",
            path=str(target),
            reason=str(error),
        ) from error
    finally:
        writer.close()
        reader.close()
    target.chmod(FILE_MODE)
    return verify(target)
