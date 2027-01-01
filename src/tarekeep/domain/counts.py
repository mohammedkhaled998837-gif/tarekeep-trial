"""Cycle counts: what is actually on the shelf, and what to do about the gap.

A count is opened at one location for one or more pooled types. The expected
quantity is the balance the ledger holds; the counted quantity is what the
operator found. Closing the count freezes the variance, and posting it turns
each variance into a movement — and, at a customer's site, into deposit money:

- fewer containers than expected means the customer lost them, so the oldest
  holdings are consumed and the deposit is forfeited;
- more than expected means the customer holds more than the ledger knew, so a
  holding is opened at the rate in force on the count date.

Posting needs a second actor: the person who counted cannot also sign off the
difference.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import Clock, to_timestamp
from tarekeep.domain import audit, pool_balances
from tarekeep.domain.container_types import require_active_type
from tarekeep.domain.parties import find_party
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import InputError, NotFoundError, RuleViolation
from tarekeep.identifiers import COUNT_SESSION
from tarekeep.spec.enums import Capability, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store.sequences import next_identifier

OPEN = "open"
CLOSED = "closed"
POSTED = "posted"


@dataclass(frozen=True)
class CountLine:
    """One type's expected, counted and missing quantity."""

    type_id: str
    expected_quantity: int
    counted_quantity: int | None
    variance_quantity: int | None

    def payload(self) -> dict[str, object]:
        return {
            "type_id": self.type_id,
            "expected_quantity": self.expected_quantity,
            "counted_quantity": self.counted_quantity,
            "variance_quantity": self.variance_quantity,
        }


@dataclass(frozen=True)
class CountSession:
    """A count in progress or completed at one location."""

    id: str
    location_party_id: str | None
    status: str
    opened_at: str
    opened_by: str
    lines: tuple[CountLine, ...] = ()

    def payload(self) -> dict[str, object]:
        return {
            "id": self.id,
            "location_party_id": self.location_party_id,
            "status": self.status,
            "opened_at": self.opened_at,
            "opened_by": self.opened_by,
            "lines": [line.payload() for line in self.lines],
        }


def open_session(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    location_reference: str | None,
    type_references: tuple[str, ...],
) -> CountSession:
    """Start a count, snapshotting what the ledger expects to be there."""
    require_capability(actor, Capability.POST_COUNT)
    if not type_references:
        raise InputError(
            "a count needs at least one container type",
            code="count.no_types",
        )
    party_id = None
    if location_reference is not None:
        party = find_party(connection, location_reference)
        if party is None:
            raise NotFoundError(
                f"no party matches {location_reference!r}",
                code="party.unknown",
                reference=location_reference,
            )
        party_id = party.id
    active = connection.execute(
        """SELECT id FROM count_sessions WHERE location_party_id IS ?
           AND status IN ('open', 'closed')""",
        (party_id,),
    ).fetchone()
    if active:
        raise RuleViolation(
            f"Count {active[0]} is unfinished. Use counts show {active[0]} before opening another.",
            code="count.unfinished",
            session=str(active[0]),
        )
    session_id = next_identifier(connection, COUNT_SESSION)
    connection.execute(
        """
        INSERT INTO count_sessions
            (id, location_party_id, status, opened_at, opened_by, closed_at, closed_by,
             posted_at, posted_by)
        VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, NULL)
        """,
        (session_id, party_id, OPEN, to_timestamp(clock.now()), actor.id),
    )
    seen: set[str] = set()
    for position, reference in enumerate(type_references):
        container_type = require_active_type(connection, reference)
        if container_type.tracking is not Tracking.POOLED:
            raise RuleViolation(
                f"type {container_type.code} is counted per serial, not in a pool",
                code="count.serial_unsupported",
                type=container_type.code,
            )
        if container_type.id in seen:
            raise InputError(
                f"type {container_type.code} is listed twice",
                code="count.duplicate_type",
                type=container_type.code,
            )
        seen.add(container_type.id)
        connection.execute(
            """
            INSERT INTO count_lines
                (session_id, position, type_id, expected_quantity, counted_quantity,
                 variance_quantity)
            VALUES (?, ?, ?, ?, NULL, NULL)
            """,
            (
                session_id,
                position,
                container_type.id,
                pool_balances.balance_at(connection, type_id=container_type.id, party_id=party_id),
            ),
        )
    opened = find(connection, session_id)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="count.open",
        entity_type="count_session",
        entity_id=opened.id,
        after=opened.payload(),
    )
    return opened


def record(
    connection: sqlite3.Connection,
    *,
    actor: Actor,
    session_id: str,
    type_reference: str,
    counted: int,
    recorded_on: date | None = None,
) -> CountSession:
    """Record what was counted for one type in an open session."""
    require_capability(actor, Capability.POST_COUNT)
    session = require_open(connection, session_id)
    if counted < 0:
        raise InputError("a counted quantity cannot be negative", code="count.negative")
    container_type = require_active_type(connection, type_reference)
    updated = connection.execute(
        """
        UPDATE count_lines SET counted_quantity = ?
        WHERE session_id = ? AND type_id = ?
        """,
        (counted, session.id, container_type.id),
    ).rowcount
    if updated == 0:
        raise RuleViolation(
            f"type {container_type.code} is not part of this count",
            code="count.type_not_counted",
            session=session.id,
            type=container_type.code,
        )
    connection.execute(
        """INSERT INTO count_readings(session_id,type_id,recorded_on,quantity)
           VALUES (?,?,?,?) ON CONFLICT(session_id,type_id,recorded_on)
           DO UPDATE SET quantity=excluded.quantity""",
        (
            session.id,
            container_type.id,
            recorded_on.isoformat() if recorded_on else session.opened_at[:10],
            counted,
        ),
    )
    return find(connection, session.id)


def close_session(
    connection: sqlite3.Connection, clock: Clock, *, actor: Actor, session_id: str
) -> CountSession:
    """Freeze the variances; every line must have been counted first."""
    require_capability(actor, Capability.POST_COUNT)
    session = require_open(connection, session_id)
    missing = [line for line in session.lines if line.counted_quantity is None]
    if missing:
        raise RuleViolation(
            f"{len(missing)} line(s) have not been counted yet",
            code="count.incomplete",
            session=session.id,
            lines=len(missing),
        )
    for line in session.lines:
        counted = 0 if line.counted_quantity is None else line.counted_quantity
        connection.execute(
            """
            UPDATE count_lines SET variance_quantity = ?
            WHERE session_id = ? AND type_id = ?
            """,
            (counted - line.expected_quantity, session.id, line.type_id),
        )
    connection.execute(
        "UPDATE count_sessions SET status = ?, closed_at = ?, closed_by = ? WHERE id = ?",
        (CLOSED, to_timestamp(clock.now()), actor.id, session.id),
    )
    closed = find(connection, session.id)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="count.close",
        entity_type="count_session",
        entity_id=closed.id,
        before={"status": OPEN},
        after=closed.payload(),
    )
    return closed


def find(connection: sqlite3.Connection, session_id: str) -> CountSession:
    """One session with its lines."""
    row = connection.execute(
        """
        SELECT id, location_party_id, status, opened_at, opened_by
        FROM count_sessions WHERE id = ?
        """,
        (session_id.strip(),),
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"no count session matches {session_id!r}",
            code="count.unknown",
            session=session_id,
        )
    line_rows = connection.execute(
        """
        SELECT type_id, expected_quantity, counted_quantity, variance_quantity
        FROM count_lines WHERE session_id = ? ORDER BY position
        """,
        (str(row["id"]),),
    ).fetchall()
    return CountSession(
        id=str(row["id"]),
        location_party_id=None
        if row["location_party_id"] is None
        else str(row["location_party_id"]),
        status=str(row["status"]),
        opened_at=str(row["opened_at"]),
        opened_by=str(row["opened_by"]),
        lines=tuple(
            CountLine(
                type_id=str(line["type_id"]),
                expected_quantity=int(line["expected_quantity"]),
                counted_quantity=None
                if line["counted_quantity"] is None
                else int(line["counted_quantity"]),
                variance_quantity=None
                if line["variance_quantity"] is None
                else int(line["variance_quantity"]),
            )
            for line in line_rows
        ),
    )


def open_sessions(connection: sqlite3.Connection) -> list[CountSession]:
    """Every session that has not been posted yet, oldest first."""
    rows = connection.execute(
        """
        SELECT id FROM count_sessions WHERE status IN (?, ?) ORDER BY opened_at, id
        """,
        (OPEN, CLOSED),
    ).fetchall()
    return [find(connection, str(row["id"])) for row in rows]


def require_open(connection: sqlite3.Connection, session_id: str) -> CountSession:
    """Resolve a session that is still open."""
    session = find(connection, session_id)
    if session.status != OPEN:
        raise RuleViolation(
            f"count {session.id} is {session.status}",
            code="count.not_open",
            session=session.id,
            status=session.status,
        )
    return session


def require_closed(connection: sqlite3.Connection, session_id: str) -> CountSession:
    """Resolve a session that was closed and is ready to post."""
    session = find(connection, session_id)
    if session.status != CLOSED:
        raise RuleViolation(
            f"count {session.id} is {session.status}, so it cannot be posted",
            code="count.not_closed",
            session=session.id,
            status=session.status,
        )
    return session
