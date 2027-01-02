"""Paying the refundable money out as one run.

The payout list says who is owed money; a run is the afternoon somebody paid them. It
writes one refund per party, all carrying the run's identifier, so the record answers
"did the December run go out, and for how much" without adding up timestamps. The run
opens first and every refund joins it in the same transaction: a run with half its
payments written is a run nobody can tell from one that was never finished.

A party that has already been paid inside the run is refused by the database, and a run
dated earlier pays only what was due on that day and is still due now: stock the customer
took since is carried by the same money.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, replace
from datetime import date

from tarekeep.clock import Clock, to_iso_date, to_timestamp
from tarekeep.domain import audit, settlements
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.refunds import RefundLine, refunds
from tarekeep.domain.settlement_queries import live_settlement
from tarekeep.domain.settlements import REFUNDED, record
from tarekeep.errors import NotFoundError, RuleViolation
from tarekeep.identifiers import PAYOUT_RUN
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor
from tarekeep.store.sequences import next_identifier


@dataclass(frozen=True)
class PayoutRun:
    """One run: the day it was paid, and every refund that went out with it."""

    id: str
    opened_on: date
    note: str | None
    lines: tuple[RefundLine, ...]

    @property
    def total_cents(self) -> int:
        return sum(line.refundable_cents for line in self.lines)

    @property
    def party_count(self) -> int:
        return len(self.lines)


def _due(connection: sqlite3.Connection, *, on: date, min_cents: int) -> list[RefundLine]:
    """What a run dated ``on`` may pay: due on that day, and not used up since."""
    now = {
        line.party_code: line.refundable_cents for line in refunds(connection, on=date.max).lines
    }
    due = [
        replace(line, refundable_cents=min(line.refundable_cents, now.get(line.party_code, 0)))
        for line in refunds(connection, on=on).lines
    ]
    return [line for line in due if line.refundable_cents >= max(min_cents, 1)]


def rehearse(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    on: date,
    min_cents: int = 0,
    method: str | None = None,
) -> PayoutRun:
    """The run as it would be paid, refusals included, with nothing written."""
    connection.execute("SAVEPOINT payout_rehearsal")
    try:
        return pay_out(connection, clock, actor=actor, on=on, min_cents=min_cents, method=method)
    finally:
        connection.execute("ROLLBACK TO SAVEPOINT payout_rehearsal")
        connection.execute("RELEASE SAVEPOINT payout_rehearsal")


def pay_out(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    on: date,
    min_cents: int = 0,
    note: str | None = None,
    method: str | None = None,
) -> PayoutRun:
    """Pay every party ahead on cash, as one run dated ``on``."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    due = _due(connection, on=on, min_cents=min_cents)
    if not due:
        return PayoutRun(id="", opened_on=on, note=note, lines=())
    run_id = next_identifier(connection, PAYOUT_RUN)
    connection.execute(
        """
        INSERT INTO payout_runs (id, opened_on, note, recorded_at, recorded_by)
        VALUES (?, ?, ?, ?, ?)
        """,
        (run_id, to_iso_date(on), note, to_timestamp(clock.now()), actor.id),
    )
    paid: list[RefundLine] = []
    for line in due:
        record(
            connection,
            clock,
            actor=actor,
            party_reference=line.party_code,
            kind=REFUNDED,
            amount_cents=line.refundable_cents,
            occurred_on=on,
            reference=run_id,
            note=note,
            method=method,
            payout_run_id=run_id,
        )
        paid.append(line)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="payout.opened",
        entity_type="payout_run",
        entity_id=run_id,
        after={
            "opened_on": to_iso_date(on),
            "parties": len(paid),
            "total_cents": sum(line.refundable_cents for line in paid),
            "note": note,
        },
    )
    return PayoutRun(id=run_id, opened_on=on, note=note, lines=tuple(paid))


def reverse_run(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    run_id: str,
    reason: str,
    on: date | None = None,
) -> tuple[str, int]:
    """Undo a whole run, one correction per refund it paid.

    A run is paid from a list, and a list can be wrong: the wrong month, a customer paid
    twice, a batch that should have waited. Correcting them one at a time means the run
    stops being a single fact, so the reversal is a run of its own - every refund in it is
    corrected with the reason, and the cash position goes back to where it was. A refund
    that was already taken back on its own is left alone.
    """
    require_capability(actor, Capability.RECORD_MOVEMENT)
    rows = connection.execute(
        "SELECT id FROM settlements WHERE payout_run_id = ? ORDER BY id", (run_id,)
    ).fetchall()
    if not rows:
        raise NotFoundError(
            "no refund run matches that id",
            code="payout_run.not_found",
            payout_run_id=run_id,
        )
    standing = connection.execute(
        f"SELECT id FROM settlements AS s WHERE payout_run_id = ? AND {live_settlement('s')} "
        "ORDER BY id",
        (run_id,),
    ).fetchall()
    if not standing:
        raise RuleViolation(
            f"every refund of {run_id} was already taken back",
            code="payout_run.already_reversed",
            payout_run_id=run_id,
        )
    reversed_cents = 0
    for row in standing:
        correction = settlements.reverse(
            connection,
            clock,
            actor=actor,
            settlement_id=str(row["id"]),
            reason=reason,
            on=on,
        )
        reversed_cents += correction.amount_cents
    audit.record(
        connection,
        clock,
        actor=actor,
        action="payout.reversed",
        entity_type="payout_run",
        entity_id=run_id,
        after={"refunds": len(standing), "reversed_cents": reversed_cents, "reason": reason},
    )
    return run_id, reversed_cents


def runs(
    connection: sqlite3.Connection,
    *,
    since: date | None = None,
    until: date | None = None,
) -> list[tuple[str, date, str | None, int, int, bool]]:
    """Every run, newest first: id, day, note, how many refunds, the total paid, reversed."""
    rows = connection.execute(
        """
        SELECT r.id AS id, r.opened_on AS opened_on, r.note AS note,
               COUNT(s.id) AS parties,
               CASE WHEN COUNT(s.id) = COUNT(c.id) THEN COALESCE(SUM(s.amount_cents), 0)
                    ELSE SUM(CASE WHEN c.id IS NULL THEN s.amount_cents ELSE 0 END)
               END AS total_cents,
               COUNT(s.id) > 0 AND COUNT(c.id) = COUNT(s.id) AS reversed
        FROM payout_runs AS r
        LEFT JOIN settlements AS s ON s.payout_run_id = r.id
        LEFT JOIN settlements AS c ON c.reverses_settlement_id = s.id
          AND (:until IS NULL OR c.occurred_on <= :until)
        WHERE (:since IS NULL OR r.opened_on >= :since)
          AND (:until IS NULL OR r.opened_on <= :until)
        GROUP BY r.id
        ORDER BY r.opened_on DESC, r.id DESC
        """,
        {
            "since": None if since is None else to_iso_date(since),
            "until": None if until is None else to_iso_date(until),
        },
    ).fetchall()
    return [
        (
            str(row["id"]),
            date.fromisoformat(str(row["opened_on"])),
            None if row["note"] is None else str(row["note"]),
            int(row["parties"]),
            int(row["total_cents"]),
            bool(row["reversed"]),
        )
        for row in rows
    ]
