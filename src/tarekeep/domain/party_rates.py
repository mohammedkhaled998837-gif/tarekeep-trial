"""Deposits agreed with one party for one container type.

A big customer negotiates its own deposit: the same crate can carry a different
price for them than for the walk-in trade. The agreement is a price over time,
like the type's own rate, so it is append-only: the price in force on the day a
container left is the price the operator owes back, and a later deal is a new row
rather than an edit of an old one.

The type's rate stays the default. This module answers the one question the issue
asks: what does this party pay for this type on this day.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock, from_timestamp, to_iso_date, to_timestamp
from tarekeep.domain import audit, deposit_rates, periods
from tarekeep.domain.container_types import require_active_type
from tarekeep.domain.parties import require_active_party
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import RuleViolation
from tarekeep.identifiers import PARTY_RATE
from tarekeep.money import require_amount_range
from tarekeep.spec.enums import Capability, PartyRole
from tarekeep.spec.models import Actor, PartyRate
from tarekeep.store.sequences import next_identifier


def set_rate(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    party_reference: str,
    type_reference: str,
    deposit_cents: int,
    effective_from: date,
    note: str | None = None,
) -> PartyRate:
    """Agree a deposit with one party, dated after its previous agreement."""
    require_capability(actor, Capability.SET_DEPOSIT_RATE)
    party = require_active_party(connection, party_reference)
    container_type = require_active_type(connection, type_reference)
    if party.role is not PartyRole.CUSTOMER:
        raise RuleViolation(
            f"{party.code} is a {party.role.value}, so no deposit is agreed with it",
            code="rate.not_a_customer",
            party=party.code,
            role=party.role.value,
        )
    require_amount_range(deposit_cents, field="deposit")
    periods.require_open(connection, effective_from)
    latest = latest_rate(connection, party_id=party.id, type_id=container_type.id)
    if latest is not None and effective_from < latest.effective_from:
        raise RuleViolation(
            "an agreed rate is append-only; the latest one starts "
            f"{to_iso_date(latest.effective_from)}",
            code="rate.not_append_only",
            party=party.code,
            type=container_type.code,
            latest_effective_from=to_iso_date(latest.effective_from),
        )
    rate_id = next_identifier(connection, PARTY_RATE)
    connection.execute(
        """
        INSERT INTO party_rates
            (id, party_id, container_type_id, deposit_cents, effective_from,
             recorded_at, recorded_by, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rate_id,
            party.id,
            container_type.id,
            deposit_cents,
            to_iso_date(effective_from),
            to_timestamp(clock.now()),
            actor.id,
            note,
        ),
    )
    agreed = PartyRate(
        id=rate_id,
        party_id=party.id,
        container_type_id=container_type.id,
        deposit_cents=deposit_cents,
        effective_from=effective_from,
        recorded_at=clock.now(),
        note=note,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.rate",
        entity_type="party",
        entity_id=party.id,
        before=None if latest is None else latest.payload(),
        after=agreed.payload(),
    )
    return agreed


def _rate(row: sqlite3.Row) -> PartyRate:
    return PartyRate(
        id=str(row["id"]),
        party_id=str(row["party_id"]),
        container_type_id=str(row["container_type_id"]),
        deposit_cents=int(row["deposit_cents"]),
        effective_from=date.fromisoformat(str(row["effective_from"])),
        recorded_at=from_timestamp(str(row["recorded_at"])),
        note=None if row["note"] is None else str(row["note"]),
    )


def rates_for(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    type_id: str | None = None,
) -> list[PartyRate]:
    """Every agreement with a party, oldest first, optionally for one type."""
    if type_id is None:
        rows = connection.execute(
            "SELECT * FROM party_rates WHERE party_id = ? ORDER BY effective_from",
            (party_id,),
        ).fetchall()
    else:
        rows = connection.execute(
            """
            SELECT * FROM party_rates
            WHERE party_id = ? AND container_type_id = ?
            ORDER BY effective_from
            """,
            (party_id, type_id),
        ).fetchall()
    return [_rate(row) for row in rows]


def latest_rate(connection: sqlite3.Connection, *, party_id: str, type_id: str) -> PartyRate | None:
    """The most recently dated agreement for one party and type."""
    row: sqlite3.Row | None = connection.execute(
        """
        SELECT * FROM party_rates
        WHERE party_id = ? AND container_type_id = ?
        ORDER BY effective_from DESC LIMIT 1
        """,
        (party_id, type_id),
    ).fetchone()
    return None if row is None else _rate(row)


def rate_in_force(
    connection: sqlite3.Connection, *, party_id: str, type_id: str, on: date
) -> PartyRate | None:
    """The agreement that applies to one party on a date, if there is one."""
    row: sqlite3.Row | None = connection.execute(
        """
        SELECT * FROM party_rates
        WHERE party_id = ? AND container_type_id = ? AND effective_from <= ?
        ORDER BY effective_from DESC LIMIT 1
        """,
        (party_id, type_id, to_iso_date(on)),
    ).fetchone()
    return None if row is None else _rate(row)


def charge_cents(connection: sqlite3.Connection, *, party_id: str, type_id: str, on: date) -> int:
    """What one container of this type costs this party on this day.

    An agreed price wins; without one the type's own rate applies, and a missing
    rate is still a refusal rather than a zero.
    """
    agreed = rate_in_force(connection, party_id=party_id, type_id=type_id, on=on)
    if agreed is not None:
        return agreed.deposit_cents
    return deposit_rates.require_rate_in_force(connection, type_id, on).deposit_cents
