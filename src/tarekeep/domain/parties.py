"""Parties: customers, carriers and depots.

A party is identified by a short operator-assigned code. Codes are the thing
people read off a docket, so they are uppercased, restricted to a readable
alphabet and never reused: a deactivated party keeps its code so old paperwork
still resolves.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date
from typing import Any

from tarekeep.clock import Clock, to_iso_date
from tarekeep.domain import audit
from tarekeep.domain.actors import clean_name
from tarekeep.domain.party_admin import (
    clean_contact,
    rename_party,
    set_active,
    set_contact,
    set_deposit_limit,
)
from tarekeep.domain.party_lookup import (
    _party,
    find_party,
    require_active_party,
    require_party,
)
from tarekeep.domain.party_merge import merge_parties
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import ConflictError, InputError
from tarekeep.identifiers import PARTY
from tarekeep.spec.enums import Capability, PartyRole
from tarekeep.spec.models import Actor, Party
from tarekeep.store.sequences import next_identifier
from tarekeep.store.sql import active_on

CODE_PATTERN = re.compile(r"^[A-Z][A-Z0-9-]{1,15}$")

__all__ = [
    "clean_code",
    "clean_contact",
    "create_party",
    "find_party",
    "list_parties",
    "merge_parties",
    "rename_party",
    "require_active_party",
    "require_party",
    "set_active",
    "set_contact",
    "set_deposit_limit",
]


def clean_code(raw: str) -> str:
    """Normalise a party code and refuse anything outside the readable alphabet."""
    code = raw.strip().upper()
    if not CODE_PATTERN.match(code):
        raise InputError(
            "party code must be 2-16 characters: a letter, then letters, digits or hyphens",
            code="input.invalid_code",
            field="code",
            value=raw,
        )
    return code


def create_party(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    code: str,
    name: str,
    role: PartyRole,
    phone: str | None = None,
    email: str | None = None,
    address: str | None = None,
) -> Party:
    """Register a party under a fresh code, with the number the depot rings."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    cleaned_code = clean_code(code)
    cleaned_name = clean_name(name, field="party name")
    party_id = next_identifier(connection, PARTY)
    try:
        connection.execute(
            """
            INSERT INTO parties
                (id, code, name, role, active, created_at, created_by, phone, email, address)
            VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
            """,
            (
                party_id,
                cleaned_code,
                cleaned_name,
                role.value,
                clock.now().isoformat(),
                actor.id,
                clean_contact(phone, field="phone"),
                clean_contact(email, field="email"),
                clean_contact(address, field="address"),
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise ConflictError(
            f"a party with code {cleaned_code} already exists",
            code="party.duplicate_code",
            code_value=cleaned_code,
        ) from exc
    created = Party(
        id=party_id,
        code=cleaned_code,
        name=cleaned_name,
        role=role,
        active=True,
        phone=clean_contact(phone, field="phone"),
        email=clean_contact(email, field="email"),
        address=clean_contact(address, field="address"),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.create",
        entity_type="party",
        entity_id=created.id,
        after=created.payload(),
    )
    return created


def list_parties(
    connection: sqlite3.Connection,
    *,
    role: PartyRole | None = None,
    include_inactive: bool = False,
    without_contact: bool = False,
    search: str | None = None,
    tag: str | None = None,
    on: date | None = None,
) -> list[Party]:
    """Parties ordered by code, filtered by role, by status, and by a name fragment.

    An operator knows the shop on the corner as "Hassan" and not as ``HSN-1``, so the
    list answers to a fragment of the name as well as to the code. ``on`` asks who was
    trading on a past day, which a switch made since does not change.
    """
    clauses: list[str] = []
    parameters: dict[str, Any] = {}
    if role is not None:
        clauses.append("role = :role")
        parameters["role"] = role.value
    if on is not None:
        clauses.append(active_on("parties"))
        parameters["on"] = to_iso_date(on)
    elif not include_inactive:
        clauses.append("active = 1")
    if without_contact:
        clauses.append("phone IS NULL AND email IS NULL")
    if search is not None and search.strip():
        clauses.append("(name LIKE :search OR code LIKE :search)")
        parameters["search"] = f"%{search.strip()}%"
    if tag is not None and tag.strip():
        clauses.append("id IN (SELECT party_id FROM party_tags WHERE tag = :tag)")
        parameters["tag"] = " ".join(tag.split()).lower()
    sql = (
        "SELECT id, code, name, role, active, deposit_limit_cents, phone, email, address "
        "FROM parties"
    )
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    rows = connection.execute(sql + " ORDER BY code", parameters).fetchall()
    return [_party(row) for row in rows]
