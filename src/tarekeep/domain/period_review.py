"""Reading the periods: what a month holds, and what changed after it closed.

Closing and reopening live in :mod:`tarekeep.domain.periods`; this module only
reads. It answers the two questions an operator asks around a close: is the month
ready, and what landed in it after the figures went out.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.errors import InputError
from tarekeep.store.sql import movement_value_cents


@dataclass(frozen=True)
class PostCloseChange:
    """A movement dated inside a period but recorded after it was closed."""

    period_id: str
    movement_id: str
    occurred_on: date
    kind: str
    quantity: int
    value_cents: int
    recorded_at: str
    actor_name: str


def post_close_changes(
    connection: sqlite3.Connection, *, period_reference: str | None = None
) -> list[PostCloseChange]:
    """Every movement that landed in a period after the figures went out.

    This is the list a manager asks for: not what the month says now, but what
    changed in it after the statement was sent. A still-closed period can only
    have such a row when the tool was bypassed, which ``db verify`` reports
    separately; a reopened one legitimately has them, and they are the point.
    """
    sql = f"""
        SELECT c.id AS period_id, m.id AS movement_id, m.occurred_on, m.kind,
               m.quantity, m.recorded_at, a.name AS actor_name,
               {movement_value_cents("m")} AS value_cents
        FROM movements AS m
        JOIN closed_periods AS c
          ON m.occurred_on BETWEEN c.period_start AND c.period_end
         AND m.recorded_at > c.closed_at
        JOIN actors AS a ON a.id = m.actor_id
        WHERE (:period_id IS NULL OR c.id = :period_id)
        ORDER BY c.period_start, m.occurred_on, m.id
    """
    rows = connection.execute(sql, {"period_id": period_reference}).fetchall()
    return [
        PostCloseChange(
            period_id=str(row["period_id"]),
            movement_id=str(row["movement_id"]),
            occurred_on=parse_iso_date(str(row["occurred_on"]), field="occurred_on"),
            kind=str(row["kind"]),
            quantity=int(row["quantity"]),
            value_cents=int(row["value_cents"]),
            recorded_at=str(row["recorded_at"]),
            actor_name=str(row["actor_name"]),
        )
        for row in rows
    ]


@dataclass(frozen=True)
class PeriodReview:
    """Everything an operator checks before signing a month off."""

    period_start: date
    period_end: date
    is_closed: bool
    closed_period_id: str | None
    movements: int
    quantity: int
    by_kind: dict[str, int]
    statements: int
    parties: int
    open_counts: int
    aged_loss_runs: int
    late_changes: int

    @property
    def ready(self) -> bool:
        """A month can be closed once nothing about it is still in flight."""
        return self.statements > 0 and self.open_counts == 0 and self.late_changes == 0

    def payload(self) -> dict[str, object]:
        return {
            "period_start": to_iso_date(self.period_start),
            "period_end": to_iso_date(self.period_end),
            "is_closed": self.is_closed,
            "closed_period_id": self.closed_period_id,
            "movements": self.movements,
            "quantity": self.quantity,
            "by_kind": self.by_kind,
            "statements": self.statements,
            "parties": self.parties,
            "open_counts": self.open_counts,
            "aged_loss_runs": self.aged_loss_runs,
            "late_changes": self.late_changes,
            "ready": self.ready,
        }


def review(connection: sqlite3.Connection, *, period_start: date, period_end: date) -> PeriodReview:
    """The state of one month: what moved, what was issued, what is unfinished."""
    if period_end < period_start:
        raise InputError(
            "the period ends before it starts",
            code="period.out_of_order",
            period_start=to_iso_date(period_start),
            period_end=to_iso_date(period_end),
        )
    bounds = {"start": to_iso_date(period_start), "end": to_iso_date(period_end)}
    kinds = connection.execute(
        """
        SELECT kind, COUNT(*) AS movements, SUM(quantity) AS quantity
        FROM movements
        WHERE occurred_on BETWEEN :start AND :end
        GROUP BY kind
        ORDER BY kind
        """,
        bounds,
    ).fetchall()
    statements = connection.execute(
        """
        SELECT COUNT(*) AS total, COUNT(DISTINCT party_id) AS parties
        FROM statements
        WHERE status = 'issued'
          AND period_start <= :end AND period_end >= :start
        """,
        bounds,
    ).fetchone()
    open_counts = int(
        connection.execute(
            "SELECT COUNT(*) FROM count_sessions WHERE status IN ('open', 'closed')"
        ).fetchone()[0]
    )
    runs = int(
        connection.execute(
            "SELECT COUNT(*) FROM aged_loss_runs WHERE as_of BETWEEN :start AND :end",
            bounds,
        ).fetchone()[0]
    )
    closed = connection.execute(
        """
        SELECT id FROM closed_periods
        WHERE reopened_at IS NULL
          AND period_start <= :end AND period_end >= :start
        ORDER BY period_start
        LIMIT 1
        """,
        bounds,
    ).fetchone()
    late = len(
        [
            change
            for change in post_close_changes(connection)
            if period_start <= change.occurred_on <= period_end
        ]
    )
    return PeriodReview(
        period_start=period_start,
        period_end=period_end,
        is_closed=closed is not None,
        closed_period_id=None if closed is None else str(closed["id"]),
        movements=sum(int(row["movements"]) for row in kinds),
        quantity=sum(int(row["quantity"]) for row in kinds),
        by_kind={str(row["kind"]): int(row["movements"]) for row in kinds},
        statements=int(statements["total"]),
        parties=int(statements["parties"]),
        open_counts=open_counts,
        aged_loss_runs=runs,
        late_changes=late,
    )
