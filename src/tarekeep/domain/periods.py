"""Closed periods: the months an operator has signed off.

Closing a period is the operator saying "this month is reported, do not add to
it". The point is not tidiness: a movement entered after the figures went out
changes a statement someone has already reconciled against, and the correction
is then invisible to whoever is looking at the old numbers.

So a closed period refuses a movement dated inside it. Reopening is allowed, and
recorded with who did it and why, because a real mistake does happen; what is not
allowed is quietly posting into a closed month.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import Clock, parse_iso_date, to_iso_date, to_timestamp
from tarekeep.domain import audit
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import InputError, NotFoundError, RuleViolation
from tarekeep.identifiers import PERIOD_CLOSE
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor
from tarekeep.store.sequences import next_identifier

MAX_NOTE_LENGTH = 500


@dataclass(frozen=True)
class ClosedPeriod:
    """One closed period, and the reopen that lifted it when there was one."""

    id: str
    period_start: date
    period_end: date
    closed_at: str
    closed_by: str
    note: str | None
    reopened_at: str | None
    reopen_reason: str | None

    @property
    def is_open(self) -> bool:
        """Whether a reopen lifted this close."""
        return self.reopened_at is not None

    def payload(self) -> dict[str, object]:
        return {
            "id": self.id,
            "period_start": to_iso_date(self.period_start),
            "period_end": to_iso_date(self.period_end),
            "closed_at": self.closed_at,
            "closed_by": self.closed_by,
            "note": self.note,
            "reopened_at": self.reopened_at,
            "reopen_reason": self.reopen_reason,
        }


def close(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    period_start: date,
    period_end: date,
    note: str | None = None,
) -> ClosedPeriod:
    """Close a period so nothing more can be posted into it."""
    require_capability(actor, Capability.MAINTAIN_DATABASE)
    if period_end < period_start:
        raise InputError(
            "the period ends before it starts",
            code="period.out_of_order",
            period_start=to_iso_date(period_start),
            period_end=to_iso_date(period_end),
        )
    if period_start > clock.now().date():
        raise RuleViolation(
            f"the period starts on {to_iso_date(period_start)}, which has not happened, "
            "so there is nothing in it to close",
            code="period.close_in_future",
            period_start=to_iso_date(period_start),
        )
    overlapping = connection.execute(
        """
        SELECT id, period_start, period_end FROM closed_periods
        WHERE reopened_at IS NULL
          AND period_start <= :end AND period_end >= :start
        """,
        {"start": to_iso_date(period_start), "end": to_iso_date(period_end)},
    ).fetchone()
    if overlapping is not None:
        raise RuleViolation(
            "a closed period already covers part of that range",
            code="period.already_closed",
            period=str(overlapping["id"]),
            period_start=str(overlapping["period_start"]),
            period_end=str(overlapping["period_end"]),
        )
    period_id = next_identifier(connection, PERIOD_CLOSE)
    connection.execute(
        """
        INSERT INTO closed_periods
            (id, period_start, period_end, closed_at, closed_by, note)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            period_id,
            to_iso_date(period_start),
            to_iso_date(period_end),
            to_timestamp(clock.now()),
            actor.id,
            _clean(note),
        ),
    )
    closed = ClosedPeriod(
        id=period_id,
        period_start=period_start,
        period_end=period_end,
        closed_at=to_timestamp(clock.now()),
        closed_by=actor.id,
        note=_clean(note),
        reopened_at=None,
        reopen_reason=None,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="period.close",
        entity_type="closed_period",
        entity_id=period_id,
        after=closed.payload(),
    )
    return closed


def reopen(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    period_reference: str,
    reason: str,
) -> ClosedPeriod:
    """Lift a close, recording who did it and why."""
    require_capability(actor, Capability.MAINTAIN_DATABASE)
    closed = require(connection, period_reference)
    if closed.is_open:
        raise RuleViolation(
            "that period is already open",
            code="period.already_open",
            period=closed.id,
            reopened_at=closed.reopened_at,
        )
    if not reason.strip():
        raise InputError("a reopen needs a reason", code="period.missing_reason")
    connection.execute(
        """
        UPDATE closed_periods
        SET reopened_at = ?, reopened_by = ?, reopen_reason = ?
        WHERE id = ?
        """,
        (to_timestamp(clock.now()), actor.id, _clean(reason), closed.id),
    )
    reopened = ClosedPeriod(
        id=closed.id,
        period_start=closed.period_start,
        period_end=closed.period_end,
        closed_at=closed.closed_at,
        closed_by=closed.closed_by,
        note=closed.note,
        reopened_at=to_timestamp(clock.now()),
        reopen_reason=_clean(reason),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="period.reopen",
        entity_type="closed_period",
        entity_id=closed.id,
        before=closed.payload(),
        after=reopened.payload(),
    )
    return reopened


def require_not_future(clock: Clock, day: date, *, code: str, subject: str) -> None:
    """Refuse a record dated after today.

    A record says something happened. Dated tomorrow, it moves a balance today for
    an event no statement yet written can show, and the operator reconciles a figure
    that includes the future. One rule, one place: the movements and the settlements
    ask this and pass their own error code.
    """
    today = clock.now().date()
    if day > today:
        raise RuleViolation(
            f"a {subject} cannot be dated after today ({today.isoformat()})",
            code=code,
            occurred_on=day.isoformat(),
            today=today.isoformat(),
        )


def require_not_before(day: date, *, floor: date, code: str, subject: str) -> None:
    """Refuse a record dated before the thing it corrects.

    A correction undoes something that happened; dated earlier, it undoes it before it
    happened, and every report that reads the pair in date order reads it backwards.
    The movements and the settlements ask this, with their own code and their own noun.
    """
    if day < floor:
        raise RuleViolation(
            f"a {subject} cannot be dated {day.isoformat()}, before {floor.isoformat()}",
            code=code,
            occurred_on=floor.isoformat(),
            correction_on=day.isoformat(),
        )


def require_open(connection: sqlite3.Connection, day: date) -> None:
    """Refuse a write dated inside a closed period."""
    row = connection.execute(
        """
        SELECT id, period_start, period_end FROM closed_periods
        WHERE reopened_at IS NULL
          AND period_start <= :day AND period_end >= :day
        ORDER BY period_start
        LIMIT 1
        """,
        {"day": to_iso_date(day)},
    ).fetchone()
    if row is None:
        return
    raise RuleViolation(
        f"{to_iso_date(day)} falls in closed period {row['id']} "
        f"({row['period_start']} to {row['period_end']})",
        code="period.closed",
        day=to_iso_date(day),
        period=str(row["id"]),
        period_start=str(row["period_start"]),
        period_end=str(row["period_end"]),
    )


def require(connection: sqlite3.Connection, reference: str) -> ClosedPeriod:
    """One closed period by id."""
    row = connection.execute(
        "SELECT * FROM closed_periods WHERE id = ?", (reference.strip(),)
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"no closed period with id {reference}",
            code="period.not_found",
            period=reference,
        )
    return _period(row)


def listing(connection: sqlite3.Connection, *, include_open: bool = True) -> list[ClosedPeriod]:
    """Every close, newest first, with the lifted ones when asked for."""
    sql = "SELECT * FROM closed_periods"
    if not include_open:
        sql += " WHERE reopened_at IS NULL"
    rows = connection.execute(sql + " ORDER BY period_start DESC, id DESC").fetchall()
    return [_period(row) for row in rows]


def _period(row: sqlite3.Row) -> ClosedPeriod:
    return ClosedPeriod(
        id=str(row["id"]),
        period_start=parse_iso_date(str(row["period_start"]), field="period_start"),
        period_end=parse_iso_date(str(row["period_end"]), field="period_end"),
        closed_at=str(row["closed_at"]),
        closed_by=str(row["closed_by"]),
        note=None if row["note"] is None else str(row["note"]),
        reopened_at=None if row["reopened_at"] is None else str(row["reopened_at"]),
        reopen_reason=None if row["reopen_reason"] is None else str(row["reopen_reason"]),
    )


def _clean(note: str | None) -> str | None:
    if note is None:
        return None
    text = " ".join(note.split())
    if not text:
        return None
    if len(text) > MAX_NOTE_LENGTH:
        raise InputError(
            f"note must be at most {MAX_NOTE_LENGTH} characters",
            code="input.text_too_long",
            field="note",
            length=len(text),
        )
    return text
