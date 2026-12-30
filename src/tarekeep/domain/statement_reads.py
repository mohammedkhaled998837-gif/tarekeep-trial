"""Reading statements back: one, one party's, or a period's.

The writing side - building, generating, superseding - lives in
:mod:`tarekeep.domain.statements`. Both need to turn a stored row into a statement,
so the two helpers that do it live here and are imported from here.
"""

from __future__ import annotations

import sqlite3
from dataclasses import fields
from datetime import date
from typing import Any

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.statement_ledger import LedgerLine
from tarekeep.errors import NotFoundError
from tarekeep.spec.enums import MovementKind
from tarekeep.spec.models import Statement, StatementLine


def find(connection: sqlite3.Connection, statement_id: str) -> Statement:
    """One issued statement with its lines, or a refusal."""
    row = connection.execute(
        """
        SELECT id, party_id, period_start, period_end, status, opening_value_cents,
               issued_value_cents, refunded_value_cents, forfeited_value_cents,
               closing_value_cents
        FROM statements WHERE id = ?
        """,
        (statement_id.strip(),),
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"no statement matches {statement_id!r}",
            code="statement.unknown",
            statement=statement_id,
        )
    return _statement(connection, row, with_lines=True)


def for_party(connection: sqlite3.Connection, *, party_id: str, limit: int = 50) -> list[Statement]:
    """Issued statements for a party, newest period first."""
    rows = connection.execute(
        """
        SELECT id, party_id, period_start, period_end, status, opening_value_cents,
               issued_value_cents, refunded_value_cents, forfeited_value_cents,
               closing_value_cents
        FROM statements WHERE party_id = ?
        ORDER BY period_start DESC LIMIT ?
        """,
        (party_id, limit),
    ).fetchall()
    return [_statement(connection, row, with_lines=False) for row in rows]


def issued_between(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> list[Statement]:
    """Every issued statement whose period overlaps the one asked for.

    A batch run needs the whole set at once, ordered by party and period so the
    document reads like a ledger rather than like a query result.
    """
    rows = connection.execute(
        """
        SELECT s.id, s.party_id, s.period_start, s.period_end, s.status,
               s.opening_value_cents, s.issued_value_cents, s.refunded_value_cents,
               s.forfeited_value_cents, s.closing_value_cents
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.status = 'issued'
          AND s.period_start <= :end AND s.period_end >= :start
        ORDER BY p.code, s.period_start, s.id
        """,
        {"start": to_iso_date(period_start), "end": to_iso_date(period_end)},
    ).fetchall()
    return [_statement(connection, row, with_lines=True) for row in rows]


def _line(line: LedgerLine) -> StatementLine:
    """The statement's view of a ledger line: the shared fields, and nothing else."""
    return StatementLine(
        **{field.name: getattr(line, field.name) for field in fields(StatementLine)}
    )


def _statement(connection: sqlite3.Connection, row: sqlite3.Row, *, with_lines: bool) -> Statement:
    fields: dict[str, Any] = dict(row)
    lines: tuple[StatementLine, ...] = ()
    if with_lines:
        line_rows = connection.execute(
            """
            SELECT movement_id, occurred_on, kind, type_id, quantity, value_cents
            FROM statement_lines WHERE statement_id = ? ORDER BY position
            """,
            (fields["id"],),
        ).fetchall()
        lines = tuple(
            StatementLine(
                movement_id=str(line["movement_id"]),
                occurred_on=parse_iso_date(str(line["occurred_on"]), field="occurred_on"),
                kind=MovementKind(str(line["kind"])),
                type_id=str(line["type_id"]),
                quantity=int(line["quantity"]),
                value_cents=int(line["value_cents"]),
            )
            for line in line_rows
        )
    return Statement(
        id=str(fields["id"]),
        party_id=str(fields["party_id"]),
        period_start=parse_iso_date(str(fields["period_start"]), field="period_start"),
        period_end=parse_iso_date(str(fields["period_end"]), field="period_end"),
        status=str(fields["status"]),
        opening_value_cents=int(fields["opening_value_cents"]),
        issued_value_cents=int(fields["issued_value_cents"]),
        refunded_value_cents=int(fields["refunded_value_cents"]),
        forfeited_value_cents=int(fields["forfeited_value_cents"]),
        closing_value_cents=int(fields["closing_value_cents"]),
        lines=lines,
    )
