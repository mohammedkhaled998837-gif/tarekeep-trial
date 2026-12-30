"""Activity: what the depot actually did over a period.

Volume reports answer the question an operator asks at the end of a week
("how much moved, and who moved it"), which the position reports cannot: they
show where things are now, not the traffic that put them there. Everything
here is read from the movement log, so a reversed movement shows as its two
halves and nothing is double counted or hidden.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.errors import InputError

_IN_PERIOD = """
    m.occurred_on BETWEEN :since AND :until
    AND (
        :party_id IS NULL
        OR m.from_party_id = :party_id
        OR m.to_party_id = :party_id
    )
"""


@dataclass(frozen=True)
class ActivityDay:
    """One day's traffic."""

    day: date
    movements: int
    quantity: int


@dataclass(frozen=True)
class ActivityActor:
    """One actor's share of the traffic."""

    actor_id: str
    actor_name: str
    movements: int
    quantity: int


@dataclass(frozen=True)
class Activity:
    """Traffic over a closed period, cut by day, actor and movement kind."""

    since: date
    until: date
    by_day: tuple[ActivityDay, ...]
    by_actor: tuple[ActivityActor, ...]
    by_kind: dict[str, int]
    movements: int
    quantity: int
    corrections: int = 0
    overrides: int = 0

    @property
    def clean_movements(self) -> int:
        """Movements that were not corrections: the traffic a period really did."""
        return self.movements - self.corrections

    def payload(self) -> dict[str, object]:
        return {
            "since": to_iso_date(self.since),
            "until": to_iso_date(self.until),
            "movements": self.movements,
            "quantity": self.quantity,
            "corrections": self.corrections,
            "overrides": self.overrides,
            "clean_movements": self.clean_movements,
        }


def _activity_rows(
    connection: sqlite3.Connection, parameters: dict[str, object]
) -> tuple[list[sqlite3.Row], list[sqlite3.Row], list[sqlite3.Row]]:
    """The three readings the report is built from: by day, by actor, by kind."""
    days = connection.execute(
        f"""
        SELECT m.occurred_on AS day,
               COUNT(*) AS movements,
               SUM(m.quantity) AS quantity
        FROM movements AS m
        WHERE {_IN_PERIOD}
        GROUP BY m.occurred_on
        ORDER BY m.occurred_on
        """,
        parameters,
    ).fetchall()
    actors = connection.execute(
        f"""
        SELECT m.actor_id AS actor_id,
               a.name AS actor_name,
               COUNT(*) AS movements,
               SUM(m.quantity) AS quantity
        FROM movements AS m
        JOIN actors AS a ON a.id = m.actor_id
        WHERE {_IN_PERIOD}
        GROUP BY m.actor_id, a.name
        ORDER BY SUM(m.quantity) DESC, a.name
        """,
        parameters,
    ).fetchall()
    kinds = connection.execute(
        f"""
        SELECT m.kind AS kind, COUNT(*) AS movements
        FROM movements AS m
        WHERE {_IN_PERIOD}
        GROUP BY m.kind
        ORDER BY COUNT(*) DESC, m.kind
        """,
        parameters,
    ).fetchall()
    return days, actors, kinds


def activity(
    connection: sqlite3.Connection,
    *,
    since: date,
    until: date,
    party_id: str | None = None,
) -> Activity:
    """Traffic between ``since`` and ``until``, both days included.

    A party filter keeps the movements that party was on either side of, so a
    transfer between two parties appears in both of their reports: the depot
    moved the containers once, and each party has a stake in that fact.
    """
    if until < since:
        raise InputError(
            "the period ends before it starts",
            code="report.period_out_of_order",
            since=to_iso_date(since),
            until=to_iso_date(until),
        )
    parameters: dict[str, object] = {
        "since": to_iso_date(since),
        "until": to_iso_date(until),
        "party_id": party_id,
    }
    days, actors, kinds = _activity_rows(connection, parameters)
    by_day = tuple(
        ActivityDay(
            day=date.fromisoformat(str(row["day"])),
            movements=int(row["movements"]),
            quantity=int(row["quantity"]),
        )
        for row in days
    )
    by_actor = tuple(
        ActivityActor(
            actor_id=str(row["actor_id"]),
            actor_name=str(row["actor_name"]),
            movements=int(row["movements"]),
            quantity=int(row["quantity"]),
        )
        for row in actors
    )
    # A period's traffic is not the same as its work: the corrections undo entries and the
    # overrides are decisions, so both are counted apart from the movements they touch.
    special = connection.execute(
        f"""
        SELECT
            COALESCE(SUM(CASE WHEN m.reverses_movement_id IS NOT NULL THEN 1 ELSE 0 END), 0)
                AS corrections,
            COALESCE(SUM(CASE WHEN m.over_cap_note IS NOT NULL THEN 1 ELSE 0 END), 0)
                AS overrides
        FROM movements AS m
        WHERE {_IN_PERIOD}
        """,
        parameters,
    ).fetchone()
    return Activity(
        since=since,
        until=until,
        by_day=by_day,
        by_actor=by_actor,
        by_kind={str(row["kind"]): int(row["movements"]) for row in kinds},
        movements=sum(day.movements for day in by_day),
        quantity=sum(day.quantity for day in by_day),
        corrections=int(special["corrections"]),
        overrides=int(special["overrides"]),
    )
