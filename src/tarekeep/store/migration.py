"""One numbered step in the schema's history."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class Migration:
    """A version, its name, and the statements that carry it there."""

    version: int
    name: str
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        """A fingerprint of the statements, taken from the statements themselves.

        A migration is history: once it has run on a database, its text is the only
        record of how that database got its shape. Editing it afterwards - a column
        added, a default changed - makes two databases at the same version hold
        different schemas, and nothing would say so. The checksum is stored when the
        migration is applied and compared on every open, so that edit is refused
        instead of shipped.
        """
        digest = hashlib.sha256()
        for statement in self.statements:
            digest.update(statement.encode("utf-8"))
        return digest.hexdigest()
