"""A party's deposit cap as it stood on a day.

The cap decides whether the next issue is refused, so "was this party over its cap
when we sent those crates?" is a question about a date, not about now. Raising a cap
today must leave the refusal that happened last month looking like a refusal: the
history is append-only, and the column on ``parties`` stays the newest value so the
ordinary read does not walk a table.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock, parse_iso_date, to_iso_date, to_timestamp
from tarekeep.domain import audit, periods
from tarekeep.errors import RuleViolation
from tarekeep.identifiers import PARTY_LIMIT
from tarekeep.money import require_amount_range
from tarekeep.spec.enums import PartyRole
from tarekeep.spec.models import Actor, Party
from tarekeep.store.sequences import next_identifier


def record_limit(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    party: Party,
    limit_cents: int | None,
    effective_from: date,
    note: str | None = None,
) -> None:
    """Write a cap change, refusing one dated after today or before the last one.

    A change dated into the past would rewrite what a closed month was refused for,
    which is the one thing the history exists to prevent.
    """
    if party.role is not PartyRole.CUSTOMER:
        raise RuleViolation(
            f"{party.code} is a {party.role.value}, so a deposit cap means nothing for it",
            code="limit.not_a_customer",
            party=party.code,
            role=party.role.value,
        )
    periods.require_not_future(
        clock, effective_from, code="limit.not_in_the_future", subject="deposit cap"
    )
    if limit_cents is not None:
        require_amount_range(limit_cents, field="deposit limit")
    newest = connection.execute(
        "SELECT max(effective_from) FROM party_deposit_limits WHERE party_id = ?",
        (party.id,),
    ).fetchone()[0]
    if newest is not None and effective_from < date.fromisoformat(str(newest)):
        raise RuleViolation(
            "a deposit cap cannot be dated before the last one "
            f"({newest}); change it from that day or later",
            code="limit.before_last",
            effective_from=effective_from.isoformat(),
            last=newest,
        )
    connection.execute(
        """
        INSERT INTO party_deposit_limits
            (id, party_id, limit_cents, effective_from, recorded_at, recorded_by, note)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            next_identifier(connection, PARTY_LIMIT),
            party.id,
            limit_cents,
            to_iso_date(effective_from),
            to_timestamp(clock.now()),
            actor.id,
            note,
        ),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.limit",
        entity_type="party",
        entity_id=party.id,
        before={"deposit_limit_cents": party.deposit_limit_cents},
        after={
            "deposit_limit_cents": limit_cents,
            "effective_from": to_iso_date(effective_from),
            "note": note,
        },
    )


def limit_in_force(connection: sqlite3.Connection, *, party_id: str, on: date) -> int | None:
    """The cap that applied to a party on a day, or ``None`` when it had none."""
    row = connection.execute(
        """
        SELECT limit_cents FROM party_deposit_limits
        WHERE party_id = :party_id AND effective_from <= :on
        ORDER BY effective_from DESC, recorded_at DESC
        LIMIT 1
        """,
        {"party_id": party_id, "on": to_iso_date(on)},
    ).fetchone()
    if row is None:
        return None
    limit = row["limit_cents"]
    return None if limit is None else int(limit)


def limits_in_force(
    connection: sqlite3.Connection, *, on: date
) -> dict[str, tuple[int | None, date]]:
    """Every party's cap on a day and the day it started, keyed by party id.

    A party absent from the result has never had a cap, which is not the same as one
    whose cap is none: the first has never been refused, the second was lifted.
    """
    rows = connection.execute(
        """
        SELECT l.party_id AS party_id, l.limit_cents AS limit_cents,
               l.effective_from AS effective_from
        FROM party_deposit_limits AS l
        JOIN (
            SELECT party_id, max(effective_from) AS newest
            FROM party_deposit_limits
            WHERE effective_from <= :on
            GROUP BY party_id
        ) AS latest
          ON latest.party_id = l.party_id AND latest.newest = l.effective_from
        WHERE l.effective_from <= :on
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    caps: dict[str, tuple[int | None, date]] = {}
    for row in rows:
        limit = row["limit_cents"]
        caps[str(row["party_id"])] = (
            None if limit is None else int(limit),
            parse_iso_date(str(row["effective_from"]), field="effective_from"),
        )
    return caps


def limit_history(
    connection: sqlite3.Connection, *, party_id: str
) -> list[tuple[date, int | None, str | None]]:
    """Every cap a party has had, oldest first, with the reason given for each."""
    rows = connection.execute(
        """
        SELECT effective_from, limit_cents, note FROM party_deposit_limits
        WHERE party_id = ?
        ORDER BY effective_from, recorded_at
        """,
        (party_id,),
    ).fetchall()
    return [
        (
            parse_iso_date(str(row["effective_from"]), field="effective_from"),
            None if row["limit_cents"] is None else int(row["limit_cents"]),
            None if row["note"] is None else str(row["note"]),
        )
        for row in rows
    ]
