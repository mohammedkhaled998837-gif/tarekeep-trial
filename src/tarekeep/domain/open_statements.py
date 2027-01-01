"""The money still owed on statements already issued, by how long it has waited.

The payment speed report says who pays slowly; this says how much money is sitting in statements
nobody has paid, bucketed by age, so a month-end can answer "what are we owed and how old is it"
without adding the unpaid rows up by hand.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import Clock, to_iso_date, to_timestamp
from tarekeep.domain import audit, statement_reads
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.settlement_queries import live_collected, position
from tarekeep.domain.statement_staleness import staleness
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor

BUCKETS = (30, 60, 90)


@dataclass(frozen=True)
class OpenStatement:
    """One statement issued and not yet answered by a collection."""

    statement_id: str
    party_code: str
    party_name: str
    issued_on: date
    closing_cents: int
    days_open: int

    def bucket(self) -> str:
        """Which age band the statement falls in."""
        for edge in BUCKETS:
            if self.days_open <= edge:
                return f"up to {edge}"
        return f"over {BUCKETS[-1]}"

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement": self.statement_id,
            "party": self.party_code,
            "name": self.party_name,
            "issued_on": self.issued_on.isoformat(),
            "closing_cents": self.closing_cents,
            "days_open": self.days_open,
            "bucket": self.bucket(),
        }


_UNANSWERED = f"""
    s.status = 'issued'
    AND NOT EXISTS (
        SELECT 1 FROM settlements AS t
        WHERE t.party_id = s.party_id AND {live_collected("t", ":until")}
          AND t.occurred_on BETWEEN date(s.generated_at) AND :until
    )
    AND NOT EXISTS (
        SELECT 1 FROM statement_closures AS c
        WHERE c.statement_id = s.id AND date(c.closed_at) <= :until
    )
"""


def pending_ids(connection: sqlite3.Connection, party_id: str) -> list[str]:
    """Use the same definition at the counter and in the open statement report."""
    rows = connection.execute(
        "SELECT s.id FROM statements AS s WHERE s.party_id = :party "
        f"AND {_UNANSWERED} ORDER BY s.id",
        {"party": party_id, "until": date.max.isoformat()},
    )
    return [str(row[0]) for row in rows]


def close_statement(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    statement_id: str,
    reason: str,
) -> None:
    """Clear an unanswered statement without booking a payment or editing its figures."""
    require_capability(actor, Capability.GENERATE_STATEMENT)
    statement = statement_reads.find(connection, statement_id)
    if not reason.strip() or statement_id not in pending_ids(connection, statement.party_id):
        raise RuleViolation(
            "closing needs an open statement and a reason", code="statement.not_open"
        )
    balance = position(connection, party_id=statement.party_id)
    if balance.held_cents or balance.liability_cents:
        raise RuleViolation(
            "return the stock and settle the account before closing the statement",
            code="statement.unsettled",
        )
    dispute = connection.execute(
        """SELECT id FROM statement_disputes WHERE statement_id = ?
           AND (status = 'open' OR (status = 'upheld' AND corrected_by IS NULL))""",
        (statement_id,),
    ).fetchone()
    if dispute:
        raise RuleViolation(
            f"Resolve {dispute[0]} first. See statements disputes.", code="statement.disputed"
        )
    if staleness(connection, statement_id).stale:
        raise RuleViolation(
            f'Use statements supersede {statement_id} --reason "late movement" first',
            code="statement.stale",
        )
    connection.execute(
        "INSERT INTO statement_closures(statement_id, closed_at, closed_by, reason) "
        "VALUES (?,?,?,?)",
        (statement_id, to_timestamp(clock.now()), actor.id, reason.strip()),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="statement.close",
        entity_type="statement",
        entity_id=statement_id,
        after={"reason": reason.strip()},
    )


def open_statements(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[OpenStatement, ...]:
    """Statements issued in the period with no collection behind them, the oldest first."""
    rows = connection.execute(
        f"""
        SELECT s.id, p.code, p.name, s.generated_at, s.closing_value_cents
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE {_UNANSWERED}
          AND date(s.generated_at) BETWEEN :since AND :until
        ORDER BY date(s.generated_at), s.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        OpenStatement(
            statement_id=str(row[0]),
            party_code=str(row[1]),
            party_name=str(row[2]),
            issued_on=datetime.fromisoformat(str(row[3])).date(),
            closing_cents=int(row[4]),
            days_open=(until - datetime.fromisoformat(str(row[3])).date()).days,
        )
        for row in rows
    )
