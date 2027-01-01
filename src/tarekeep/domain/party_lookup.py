"""Finding a party: one lookup every other party module reads through.

Codes are the thing people read off a docket, so the lookup accepts either the identifier
or the code, case-insensitively, and refuses what it cannot resolve with a typed error. It
lives on its own so the modules that write parties can depend on it without depending on
each other.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from tarekeep.errors import NotFoundError, RuleViolation
from tarekeep.spec.enums import PartyRole
from tarekeep.spec.models import Party


def find_party(connection: sqlite3.Connection, reference: str) -> Party | None:
    """Resolve a party by identifier or by code, case-insensitively."""
    needle = reference.strip()
    row = connection.execute(
        """
        SELECT id, code, name, role, active, deposit_limit_cents, phone, email, address
        FROM parties
        WHERE id = ? OR upper(code) = upper(?)
        """,
        (needle, needle),
    ).fetchone()
    return None if row is None else _party(row)


def require_party(connection: sqlite3.Connection, reference: str) -> Party:
    """Resolve a party or refuse the request."""
    party = find_party(connection, reference)
    if party is None:
        raise NotFoundError(
            f"no party matches {reference!r}",
            code="party.unknown",
            reference=reference,
        )
    return party


def require_active_party(connection: sqlite3.Connection, reference: str) -> Party:
    """Resolve a party that is still trading."""
    party = require_party(connection, reference)
    if not party.active:
        raise RuleViolation(
            f"party {party.code} is not active. Use parties activate {party.code} to resume.",
            code="party.inactive",
            party=party.code,
        )
    return party


def _party(row: sqlite3.Row) -> Party:
    fields: dict[str, Any] = dict(row)
    limit = fields.get("deposit_limit_cents")
    phone = fields.get("phone")
    email = fields.get("email")
    address = fields.get("address")
    return Party(
        id=str(fields["id"]),
        code=str(fields["code"]),
        name=str(fields["name"]),
        role=PartyRole(str(fields["role"])),
        active=bool(fields["active"]),
        deposit_limit_cents=None if limit is None else int(limit),
        phone=None if phone is None else str(phone),
        email=None if email is None else str(email),
        address=None if address is None else str(address),
    )
