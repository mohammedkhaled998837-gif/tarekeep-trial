"""The state one command invocation carries.

The database opens on first use rather than at parse time, so ``--help`` and
argument errors never touch a file. The signed-in actor is resolved once and
then required by every command that writes.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from tarekeep.clock import Clock
from tarekeep.domain.actors import require_actor
from tarekeep.errors import InputError
from tarekeep.spec.models import Actor
from tarekeep.store import Database


@dataclass
class AppContext:
    """Everything a command needs that the parser already decided."""

    db_path: Path
    clock: Clock
    as_json: bool
    actor_reference: str | None = None
    _database: Database | None = field(default=None, repr=False)
    _actor: Actor | None = field(default=None, repr=False)

    @property
    def database(self) -> Database:
        """The open database, migrated on first access."""
        if self._database is None:
            self._database = Database.open(self.db_path, self.clock)
        return self._database

    @property
    def connection(self) -> object:
        """The live SQLite connection."""
        return self.database.connection

    def actor(self, *, required: bool = True) -> Actor | None:
        """The signed-in actor, resolved once per run."""
        if self._actor is None:
            if self.actor_reference is None:
                if required:
                    raise InputError(
                        "this command writes, so it needs --actor",
                        code="input.actor_required",
                    )
                return None
            self._actor = require_actor(self.database.connection, self.actor_reference)
        return self._actor

    def signed_in(self) -> Actor:
        """The actor every write needs, refused when the run has none.

        A command that writes cannot proceed without a signature, and the refusal
        is the same one ``actor()`` raises; this returns the actor so the caller
        does not have to re-state that it cannot be missing.
        """
        actor = self.actor()
        if actor is None:  # pragma: no cover - actor(required=True) raises first
            raise InputError(
                "this command writes, so it needs --actor", code="input.actor_required"
            )
        return actor

    @contextmanager
    def signed_transaction(self) -> Iterator[tuple[sqlite3.Connection, Actor]]:
        """Resolve the signer before opening the transaction for a change."""
        signer = self.signed_in()
        with self.database.transaction() as connection:
            yield connection, signer

    def close(self) -> None:
        """Close the database if it was opened."""
        if self._database is not None:
            self._database.close()
