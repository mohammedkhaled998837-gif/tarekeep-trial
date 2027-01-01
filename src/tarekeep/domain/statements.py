"""Statements: what one party's deposit balance did over a period.

A statement is built from the ledger, never typed in. Opening value is the
position the day before the period starts; every movement in the period
contributes its own value at the rate that was actually charged; closing value
is the opening plus what went out, less what came back and what was forfeited.

The closing value is computed twice, once by adding up the period and once
straight from the open lots. If the two disagree the ledger has drifted, and
the statement refuses to be issued rather than showing a plausible number.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import Clock, to_iso_date, to_timestamp
from tarekeep.domain import audit
from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.domain.parties import list_parties, require_party
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.statement_ledger import (
    FORFEIT_KINDS,
    INCOMING_KINDS,
    REFUND_KINDS,
    LedgerLine,
    bucket_for,
    movement_balances,
    opening_value,
    period_lines,
)
from tarekeep.domain.statement_reads import _line, find, for_party, issued_between
from tarekeep.domain.statement_staleness import staleness
from tarekeep.errors import NotFoundError, RuleViolation, StoreError, TarekeepError
from tarekeep.identifiers import STATEMENT
from tarekeep.spec.enums import Capability, PartyRole
from tarekeep.spec.models import Actor, Statement
from tarekeep.store.sequences import next_identifier

__all__ = [
    "BatchOutcome",
    "build",
    "find",
    "for_party",
    "generate",
    "generate_for_all",
    "issued_between",
    "supersede",
]

ISSUED = "issued"
SUPERSEDED = "superseded"


def build(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    period_start: date,
    period_end: date,
) -> Statement:
    """Assemble a statement for a period without writing anything."""
    if period_end < period_start:
        raise RuleViolation(
            "a statement period cannot end before it starts",
            code="statement.backwards_period",
            period_start=to_iso_date(period_start),
            period_end=to_iso_date(period_end),
        )
    opening = opening_value(connection, party_id=party_id, before=period_start)
    ledger_lines = period_lines(
        connection, party_id=party_id, period_start=period_start, period_end=period_end
    )
    totals = {"issued": 0, "refunded": 0, "forfeited": 0}
    for line in ledger_lines:
        bucket = bucket_for(line.kind, incoming=_flows_to(line, party_id))
        if bucket is not None:
            totals[bucket] += line.value_cents
    issued, refunded, forfeited = totals["issued"], totals["refunded"], totals["forfeited"]
    closing = opening + issued - refunded - forfeited
    _require_closing_matches_the_lots(
        connection, party_id=party_id, period_end=period_end, closing=closing
    )
    _require_mirrored_movements(
        connection, party_id=party_id, period_start=period_start, period_end=period_end
    )
    return Statement(
        id=None,
        party_id=party_id,
        period_start=period_start,
        period_end=period_end,
        status=ISSUED,
        opening_value_cents=opening,
        issued_value_cents=issued,
        refunded_value_cents=refunded,
        forfeited_value_cents=forfeited,
        closing_value_cents=closing,
        lines=tuple(_line(line) for line in ledger_lines),
    )


def generate(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    party_reference: str,
    period_start: date,
    period_end: date,
) -> Statement:
    """Build a statement and record it as issued, refusing an overlap."""
    require_capability(actor, Capability.GENERATE_STATEMENT)
    party = require_party(connection, party_reference)
    if party.role is not PartyRole.CUSTOMER:
        raise RuleViolation(
            f"{party.code} is a {party.role.value}, so it has no deposit account to statement",
            code="statement.not_a_customer",
            party=party.code,
            role=party.role.value,
        )
    _refuse_overlap(connection, party_id=party.id, period_start=period_start, period_end=period_end)
    statement = build(
        connection, party_id=party.id, period_start=period_start, period_end=period_end
    )
    statement_id = next_identifier(connection, STATEMENT)
    connection.execute(
        """
        INSERT INTO statements
            (id, party_id, period_start, period_end, status, opening_value_cents,
             issued_value_cents, refunded_value_cents, forfeited_value_cents,
             closing_value_cents, generated_at, generated_by, superseded_by)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
        """,
        (
            statement_id,
            party.id,
            to_iso_date(period_start),
            to_iso_date(period_end),
            ISSUED,
            statement.opening_value_cents,
            statement.issued_value_cents,
            statement.refunded_value_cents,
            statement.forfeited_value_cents,
            statement.closing_value_cents,
            to_timestamp(clock.now()),
            actor.id,
        ),
    )
    connection.executemany(
        """
        INSERT INTO statement_lines
            (statement_id, position, movement_id, occurred_on, kind, type_id, quantity, value_cents)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                statement_id,
                position,
                line.movement_id,
                to_iso_date(line.occurred_on),
                line.kind.value,
                line.type_id,
                line.quantity,
                line.value_cents,
            )
            for position, line in enumerate(statement.lines)
        ],
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="statement.issue",
        entity_type="statement",
        entity_id=statement_id,
        after={
            "party_id": party.id,
            "period_start": to_iso_date(period_start),
            "period_end": to_iso_date(period_end),
            "closing_value_cents": statement.closing_value_cents,
        },
    )
    return find(connection, statement_id)


@dataclass(frozen=True)
class BatchOutcome:
    """What a month-end run did, party by party."""

    created: tuple[str, ...]
    skipped: tuple[tuple[str, str], ...]
    failed: tuple[tuple[str, str], ...]

    def payload(self) -> dict[str, object]:
        return {
            "created": list(self.created),
            "skipped": [{"party": party, "code": code} for party, code in self.skipped],
            "failed": [{"party": party, "code": code} for party, code in self.failed],
        }


def generate_for_all(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    period_start: date,
    period_end: date,
    tag: str | None = None,
) -> BatchOutcome:
    """Issue one statement per trading party, skipping the ones already covered.

    Each party is its own savepoint: a party whose period is already issued, or
    whose ledger does not reconcile, does not stop the rest of the run. The
    outcome says exactly which parties were skipped and why.
    """
    require_capability(actor, Capability.GENERATE_STATEMENT)
    created: list[str] = []
    skipped: list[tuple[str, str]] = []
    failed: list[tuple[str, str]] = []
    for party in list_parties(connection, tag=tag, role=PartyRole.CUSTOMER):
        connection.execute("SAVEPOINT statement_batch")
        try:
            statement = generate(
                connection,
                clock,
                actor=actor,
                party_reference=party.code,
                period_start=period_start,
                period_end=period_end,
            )
        except RuleViolation as error:
            connection.execute("ROLLBACK TO SAVEPOINT statement_batch")
            if error.code == "statement.overlap":
                skipped.append((party.code, error.code))
            else:
                failed.append((party.code, error.code))
        except TarekeepError as error:
            connection.execute("ROLLBACK TO SAVEPOINT statement_batch")
            failed.append((party.code, error.code))
        else:
            created.append(statement.id or party.code)
        finally:
            connection.execute("RELEASE SAVEPOINT statement_batch")
    return BatchOutcome(created=tuple(created), skipped=tuple(skipped), failed=tuple(failed))


def _require_supersedable(
    connection: sqlite3.Connection,
    statement_id: str,
    *,
    reason: str,
    require_stale: bool,
) -> tuple[Statement, str]:
    """The statement, if it can still be replaced: issued, and stale when asked."""
    previous = find(connection, statement_id)
    if require_stale and previous.id is not None:
        current = staleness(connection, previous.id)
        if not current.stale:
            raise RuleViolation(
                f"statement {previous.id} still describes its period; "
                "nothing landed in it after it was issued. "
                "Pass --force to replace it anyway",
                code="statement.current",
                statement=previous.id,
                hint="pass --force to replace it anyway",
            )
    if previous.id is None:  # pragma: no cover - find() only returns stored statements
        raise NotFoundError("no such statement", code="statement.unknown", statement=statement_id)
    if previous.status != ISSUED:
        raise RuleViolation(
            f"statement {previous.id} is {previous.status} and cannot be superseded",
            code="statement.not_issued",
            statement=previous.id,
            status=previous.status,
        )
    if not reason.strip():
        raise RuleViolation(
            "a superseded statement needs a reason",
            code="statement.missing_reason",
            statement=previous.id,
        )
    return previous, str(previous.id)


def _store_replacement(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    previous_id: str,
    previous: Statement,
    replacement: Statement,
    reason: str,
) -> str:
    """Write the replacement and its lines, mark the old one superseded, and sign it."""
    statement_id = next_identifier(connection, STATEMENT)
    connection.execute(
        """
        INSERT INTO statements
            (id, party_id, period_start, period_end, status, opening_value_cents,
             issued_value_cents, refunded_value_cents, forfeited_value_cents,
             closing_value_cents, generated_at, generated_by, superseded_by)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
        """,
        (
            statement_id,
            previous.party_id,
            to_iso_date(previous.period_start),
            to_iso_date(previous.period_end),
            ISSUED,
            replacement.opening_value_cents,
            replacement.issued_value_cents,
            replacement.refunded_value_cents,
            replacement.forfeited_value_cents,
            replacement.closing_value_cents,
            to_timestamp(clock.now()),
            actor.id,
        ),
    )
    connection.executemany(
        """
        INSERT INTO statement_lines
            (statement_id, position, movement_id, occurred_on, kind, type_id, quantity,
             value_cents)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                statement_id,
                position,
                line.movement_id,
                to_iso_date(line.occurred_on),
                line.kind.value,
                line.type_id,
                line.quantity,
                line.value_cents,
            )
            for position, line in enumerate(replacement.lines)
        ],
    )
    connection.execute(
        "UPDATE statements SET status = ?, superseded_by = ? WHERE id = ?",
        (SUPERSEDED, statement_id, previous_id),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="statement.supersede",
        entity_type="statement",
        entity_id=previous_id,
        before={"status": previous.status, "closing_value_cents": previous.closing_value_cents},
        after={
            "status": SUPERSEDED,
            "superseded_by": statement_id,
            "closing_value_cents": replacement.closing_value_cents,
            "reason": reason.strip(),
        },
    )
    return statement_id


def preview_supersede(
    connection: sqlite3.Connection,
    *,
    statement_id: str,
    require_stale: bool = False,
) -> Statement:
    """What the replacement would say, without storing it.

    Reissuing a statement is a letter to a customer, so the operator gets to read
    the corrected figures first. Nothing is written: the same checks run, the same
    period is rebuilt, and the row is thrown away.
    """
    previous, _ = _require_supersedable(
        connection, statement_id, reason="preview", require_stale=require_stale
    )
    return build(
        connection,
        party_id=previous.party_id,
        period_start=previous.period_start,
        period_end=previous.period_end,
    )


def supersede(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    statement_id: str,
    reason: str,
    require_stale: bool = False,
) -> Statement:
    """Replace an issued statement with a fresh one for the same period.

    Corrections happen: a movement is found late, a docket was mislaid. The
    issued statement stays on record as superseded, and the replacement carries
    the same period and the current ledger.
    """
    require_capability(actor, Capability.GENERATE_STATEMENT)
    previous, previous_id = _require_supersedable(
        connection, statement_id, reason=reason, require_stale=require_stale
    )
    replacement = build(
        connection,
        party_id=previous.party_id,
        period_start=previous.period_start,
        period_end=previous.period_end,
    )
    new_id = _store_replacement(
        connection,
        clock,
        actor=actor,
        previous_id=previous_id,
        previous=previous,
        replacement=replacement,
        reason=reason,
    )
    return find(connection, new_id)


def _flows_to(line: LedgerLine, party_id: str) -> bool:
    """Whether the movement brought containers to the party rather than from it."""
    return line.to_party_id == party_id


def _require_closing_matches_the_lots(
    connection: sqlite3.Connection, *, party_id: str, period_end: date, closing: int
) -> None:
    """Refuse a statement whose closing value the open lots do not agree with.

    The closing is computed twice: once by adding the period to the opening, and once
    straight from the lots the party still holds on the last day. If the two disagree
    the ledger has drifted, and a statement that shows the plausible one is worse than
    no statement at all.
    """
    from_lots = sum(
        lot.value_cents()
        for lot in outstanding_as_of(connection, on=period_end)
        if lot.party_id == party_id
    )
    if from_lots != closing:
        raise StoreError(
            "the period adds up to a closing the open lots do not agree with",
            code="statement.closing_mismatch",
            party_id=party_id,
            period_end=to_iso_date(period_end),
            closing_cents=closing,
            lots_cents=from_lots,
        )


def _require_mirrored_movements(
    connection: sqlite3.Connection, *, party_id: str, period_start: date, period_end: date
) -> None:
    """Refuse a statement when a movement and the holdings behind it disagree."""
    for balance in movement_balances(connection, period_start=period_start, period_end=period_end):
        if balance.to_party_id == party_id and balance.kind in INCOMING_KINDS:
            expected, actual, side = balance.quantity, balance.issued_quantity, "issued"
        elif balance.from_party_id == party_id and balance.kind in REFUND_KINDS | FORFEIT_KINDS:
            expected, actual, side = balance.quantity, balance.consumed_quantity, "consumed"
        else:
            continue
        if expected != actual:
            raise StoreError(
                "a movement does not match the deposit ledger behind it",
                code="statement.movement_mismatch",
                movement=balance.movement_id,
                kind=balance.kind.value,
                quantity=expected,
                side=side,
                recorded=actual,
            )


def _refuse_overlap(
    connection: sqlite3.Connection, *, party_id: str, period_start: date, period_end: date
) -> None:
    """Two issued statements for one party may not cover the same day."""
    row = connection.execute(
        """
        SELECT id, period_start, period_end FROM statements
        WHERE party_id = ? AND status = ?
          AND NOT (period_end < ? OR period_start > ?)
        LIMIT 1
        """,
        (party_id, ISSUED, to_iso_date(period_start), to_iso_date(period_end)),
    ).fetchone()
    if row is not None:
        raise RuleViolation(
            "a statement already covers part of that period",
            code="statement.overlap",
            statement=str(row["id"]),
            period_start=str(row["period_start"]),
            period_end=str(row["period_end"]),
        )
