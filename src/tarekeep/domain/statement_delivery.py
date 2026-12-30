"""What happened to a statement after it was issued.

A statement sitting in the ledger is not a statement the customer has seen. This module keeps
the other half of the record: that the page went out, how it went, who took it and on what day,
so the depot can tell a customer waiting on their period's paperwork from one that already has it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any

from tarekeep.clock import Clock, parse_iso_date, to_iso_date, to_timestamp
from tarekeep.domain import audit, periods
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import InputError, NotFoundError, RuleViolation
from tarekeep.identifiers import STATEMENT_DELIVERY
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor
from tarekeep.store.sequences import next_identifier

DELIVERY_METHODS = ("printed", "emailed", "posted", "handed")
MAX_RECIPIENT_LENGTH = 80
MAX_NOTE_LENGTH = 300


@dataclass(frozen=True)
class Delivery:
    """One statement handed over, as the ledger remembers it."""

    id: str
    statement_id: str
    party_code: str
    period_start: date
    period_end: date
    method: str
    recipient: str | None
    note: str | None
    delivered_on: date
    recorded_at: str
    recorded_by: str

    def payload(self) -> dict[str, object]:
        """The delivery as the JSON surface shows it."""
        return {
            "id": self.id,
            "statement_id": self.statement_id,
            "party": self.party_code,
            "period_start": to_iso_date(self.period_start),
            "period_end": to_iso_date(self.period_end),
            "method": self.method,
            "recipient": self.recipient,
            "note": self.note,
            "delivered_on": to_iso_date(self.delivered_on),
            "recorded_at": self.recorded_at,
            "recorded_by": self.recorded_by,
        }


@dataclass(frozen=True)
class Waiting:
    """A current statement nobody has recorded handing over."""

    statement_id: str
    party_code: str
    party_name: str
    period_start: date
    period_end: date
    days_waiting: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement_id": self.statement_id,
            "party": self.party_code,
            "name": self.party_name,
            "period_start": to_iso_date(self.period_start),
            "period_end": to_iso_date(self.period_end),
            "days_waiting": self.days_waiting,
        }


_READ = """
    SELECT d.id, d.statement_id, p.code, s.period_start, s.period_end, d.method,
           d.recipient, d.note, d.delivered_on, d.recorded_at, a.name
    FROM statement_deliveries AS d
    JOIN statements AS s ON s.id = d.statement_id
    JOIN parties AS p ON p.id = s.party_id
    JOIN actors AS a ON a.id = d.recorded_by
"""


def _row_to_delivery(row: tuple[Any, ...]) -> Delivery:
    return Delivery(
        id=str(row[0]),
        statement_id=str(row[1]),
        party_code=str(row[2]),
        period_start=parse_iso_date(str(row[3]), field="period_start"),
        period_end=parse_iso_date(str(row[4]), field="period_end"),
        method=str(row[5]),
        recipient=None if row[6] is None else str(row[6]),
        note=None if row[7] is None else str(row[7]),
        delivered_on=parse_iso_date(str(row[8]), field="delivered_on"),
        recorded_at=str(row[9]),
        recorded_by=str(row[10]),
    )


def _clean(raw: str | None, *, field: str, limit: int) -> str | None:
    if raw is None:
        return None
    text = " ".join(raw.split())
    if not text:
        return None
    if len(text) > limit:
        raise InputError(
            f"{field} must be at most {limit} characters",
            code="input.text_too_long",
            field=field,
            length=len(text),
        )
    return text


def record(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    statement_id: str,
    method: str,
    recipient: str | None,
    note: str | None,
    delivered_on: date,
) -> Delivery:
    """Record that one statement reached the customer.

    A statement is handed over once. Recording it twice would make the day it went out a
    question, and the second date is never the one the argument is about.
    """
    require_capability(actor, Capability.GENERATE_STATEMENT)
    if method not in DELIVERY_METHODS:
        raise InputError(
            f"method must be one of {', '.join(DELIVERY_METHODS)}",
            code="statement.delivery_method_unknown",
            method=method,
        )
    row = connection.execute(
        "SELECT period_end, generated_at, superseded_by FROM statements WHERE id = ?",
        (statement_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"no statement {statement_id}",
            code="statement.unknown",
            statement=statement_id,
        )
    periods.require_not_future(
        clock, delivered_on, code="statement.delivery_in_future", subject="handover"
    )
    if row["superseded_by"] is not None:
        raise RuleViolation(
            f"statement {statement_id} was replaced by {row['superseded_by']}, "
            "so it is not the page the customer is owed",
            code="statement.delivery_superseded",
            statement=statement_id,
            replacement=str(row["superseded_by"]),
        )
    period_end = parse_iso_date(str(row[0]), field="period_end")
    if delivered_on < period_end:
        raise RuleViolation(
            f"statement {statement_id} covers up to {period_end.isoformat()}, "
            f"so it cannot have gone out on {delivered_on.isoformat()}",
            code="statement.delivery_before_period_end",
            statement=statement_id,
            period_end=period_end.isoformat(),
        )
    already = connection.execute(
        "SELECT delivered_on, method FROM statement_deliveries WHERE statement_id = ?",
        (statement_id,),
    ).fetchone()
    if already is not None:
        raise RuleViolation(
            f"statement {statement_id} was already recorded as {already[1]} on {already[0]}",
            code="statement.already_delivered",
            statement=statement_id,
            delivered_on=str(already[0]),
            method=str(already[1]),
        )
    now = to_timestamp(clock.now())
    delivery_id = next_identifier(connection, STATEMENT_DELIVERY)
    connection.execute(
        """
        INSERT INTO statement_deliveries (
            id, statement_id, method, recipient, note, delivered_on, recorded_at, recorded_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            delivery_id,
            statement_id,
            method,
            _clean(recipient, field="recipient", limit=MAX_RECIPIENT_LENGTH),
            _clean(note, field="note", limit=MAX_NOTE_LENGTH),
            to_iso_date(delivered_on),
            now,
            actor.id,
        ),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="statement.deliver",
        entity_type="statement",
        entity_id=statement_id,
        before=None,
        after={"method": method, "delivered_on": to_iso_date(delivered_on), "id": delivery_id},
    )
    return require(connection, delivery_id)


def require(connection: sqlite3.Connection, delivery_id: str) -> Delivery:
    """One delivery row, by its identifier."""
    row = connection.execute(f"{_READ} WHERE d.id = ?", (delivery_id,)).fetchone()
    if row is None:  # pragma: no cover - the row was just written
        raise NotFoundError(
            f"no delivery {delivery_id}", code="statement.delivery_unknown", delivery=delivery_id
        )
    return _row_to_delivery(row)


def for_party(connection: sqlite3.Connection, *, party_id: str) -> list[Delivery]:
    """Every recorded delivery for one customer, newest first."""
    rows = connection.execute(
        f"{_READ} WHERE s.party_id = ? ORDER BY d.delivered_on DESC, d.recorded_at DESC",
        (party_id,),
    ).fetchall()
    return [_row_to_delivery(row) for row in rows]


def between(connection: sqlite3.Connection, *, since: date, until: date) -> list[Delivery]:
    """Every delivery recorded in a stretch of days, oldest first."""
    rows = connection.execute(
        f"{_READ} WHERE d.delivered_on >= ? AND d.delivered_on <= ? "
        "ORDER BY d.delivered_on, p.code",
        (to_iso_date(since), to_iso_date(until)),
    ).fetchall()
    return [_row_to_delivery(row) for row in rows]


def waiting(
    connection: sqlite3.Connection,
    *,
    today: date,
    min_days: int = 0,
    party_id: str | None = None,
) -> list[Waiting]:
    """Current statements with no delivery recorded, oldest period first.

    A superseded statement is skipped: it has been replaced, and the customer is owed the
    replacement, not the page that no longer describes their period.
    """
    clauses = [
        "s.superseded_by IS NULL",
        "NOT EXISTS (SELECT 1 FROM statement_deliveries AS d WHERE d.statement_id = s.id)",
    ]
    parameters: dict[str, object] = {}
    if party_id is not None:
        clauses.append("s.party_id = :party_id")
        parameters["party_id"] = party_id
    rows = connection.execute(
        f"""
        SELECT s.id, p.code, p.name, s.period_start, s.period_end, s.generated_at
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE {" AND ".join(clauses)}
        ORDER BY s.period_start, p.code
        """,
        parameters,
    ).fetchall()
    out: list[Waiting] = []
    for row in rows:
        generated = parse_iso_date(str(row[5])[:10], field="generated_at")
        days = (today - generated).days
        if days < min_days:
            continue
        out.append(
            Waiting(
                statement_id=str(row[0]),
                party_code=str(row[1]),
                party_name=str(row[2]),
                period_start=parse_iso_date(str(row[3]), field="period_start"),
                period_end=parse_iso_date(str(row[4]), field="period_end"),
                days_waiting=days,
            )
        )
    return out


__all__ = [
    "DELIVERY_METHODS",
    "Delivery",
    "Waiting",
    "between",
    "for_party",
    "record",
    "record_batch",
    "waiting",
]


def record_batch(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    method: str,
    delivered_on: date,
    recipient: str | None = None,
    note: str | None = None,
    party_id: str | None = None,
    min_days: int = 0,
) -> list[Delivery]:
    """Record a whole print run: every current statement nobody has handed over.

    The depot prints the period's statements in one go and walks them round. Recording that
    one by one is forty chances to forget one, so the run is recorded as it happened, and a
    statement that fails is reported rather than silently skipped.
    """
    today = clock.now().date()
    waiting = waiting_statements(connection, today=today, min_days=min_days, party_id=party_id)
    written: list[Delivery] = []
    for item in waiting:
        written.append(
            record(
                connection,
                clock,
                actor=actor,
                statement_id=item.statement_id,
                method=method,
                recipient=recipient,
                note=note,
                delivered_on=delivered_on,
            )
        )
    return written


def waiting_statements(
    connection: sqlite3.Connection,
    *,
    today: date,
    min_days: int = 0,
    party_id: str | None = None,
) -> list[Waiting]:
    """The waiting list, named the way the batch needs it."""
    return waiting(connection, today=today, min_days=min_days, party_id=party_id)
