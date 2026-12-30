"""Exporting one party's ledger as a portable document.

The export is the answer to "send me everything you hold on this customer": the
party record, every open lot, every movement that touched it and every statement
issued to it, in one JSON document that another system can read.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any

from tarekeep.clock import to_iso_date
from tarekeep.domain import movement_records, statements
from tarekeep.domain.container_types import list_types
from tarekeep.domain.holding_queries import open_holdings
from tarekeep.domain.parties import require_party
from tarekeep.domain.pool_balances import balance_at
from tarekeep.spec.enums import Tracking


def party_document(connection: sqlite3.Connection, *, party_reference: str) -> dict[str, Any]:
    """Everything the ledger holds about one party."""
    party = require_party(connection, party_reference)
    holdings = open_holdings(connection, party_id=party.id)
    movements = movement_records.for_party(connection, party_id=party.id)
    issued = statements.for_party(connection, party_id=party.id)
    balances = {}
    for container_type in list_types(connection, include_inactive=True):
        if container_type.tracking is not Tracking.POOLED:
            continue
        held = balance_at(connection, type_id=container_type.id, party_id=party.id)
        if held:
            balances[container_type.code] = held
    return {
        "party": party.payload(),
        "holdings": [holding.payload() for holding in holdings],
        "movements": [movement.payload() for movement in movements],
        "statements": [statement.payload() for statement in issued],
        "pooled_balances": balances,
    }


@dataclass(frozen=True)
class StatementRow:
    """One statement line flattened for an accounting export."""

    statement_id: str
    party_code: str
    occurred_on: date
    kind: str
    type_code: str
    quantity: int
    value_cents: int

    def as_record(self) -> dict[str, str]:
        """The row as text columns, which is what a CSV file holds."""
        return {
            "statement_id": self.statement_id,
            "party_code": self.party_code,
            "occurred_on": to_iso_date(self.occurred_on),
            "kind": self.kind,
            "type_code": self.type_code,
            "quantity": str(self.quantity),
            "value_cents": str(self.value_cents),
        }


STATEMENT_COLUMNS = (
    "statement_id",
    "party_code",
    "occurred_on",
    "kind",
    "type_code",
    "quantity",
    "value_cents",
)


def statement_rows(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> list[StatementRow]:
    """Every issued statement line whose period overlaps the one asked for."""
    rows = connection.execute(
        """
        SELECT s.id AS statement_id, p.code AS party_code, l.occurred_on, l.kind,
               t.code AS type_code, l.quantity, l.value_cents
        FROM statement_lines AS l
        JOIN statements AS s ON s.id = l.statement_id
        JOIN parties AS p ON p.id = s.party_id
        JOIN container_types AS t ON t.id = l.type_id
        WHERE s.status = 'issued'
          AND s.period_end >= :period_start
          AND s.period_start <= :period_end
        ORDER BY p.code, l.occurred_on, l.movement_id
        """,
        {
            "period_start": to_iso_date(period_start),
            "period_end": to_iso_date(period_end),
        },
    ).fetchall()
    return [
        StatementRow(
            statement_id=str(row["statement_id"]),
            party_code=str(row["party_code"]),
            occurred_on=date.fromisoformat(str(row["occurred_on"])),
            kind=str(row["kind"]),
            type_code=str(row["type_code"]),
            quantity=int(row["quantity"]),
            value_cents=int(row["value_cents"]),
        )
        for row in rows
    ]


@dataclass(frozen=True)
class MovementRow:
    """One movement as the journal shows it."""

    movement_id: str
    occurred_on: date
    kind: str
    type_code: str
    quantity: int
    from_party: str
    to_party: str
    actor_name: str
    reference: str
    note: str

    def as_record(self) -> dict[str, str]:
        """The row as text columns, which is what a CSV file holds."""
        return {
            "movement_id": self.movement_id,
            "occurred_on": to_iso_date(self.occurred_on),
            "kind": self.kind,
            "type_code": self.type_code,
            "quantity": str(self.quantity),
            "from_party": self.from_party,
            "to_party": self.to_party,
            "actor": self.actor_name,
            "reference": self.reference,
            "note": self.note,
        }


MOVEMENT_COLUMNS = (
    "movement_id",
    "occurred_on",
    "kind",
    "type_code",
    "quantity",
    "from_party",
    "to_party",
    "actor",
    "reference",
    "note",
)


def movement_rows(
    connection: sqlite3.Connection,
    *,
    period_start: date,
    period_end: date,
    party_id: str | None = None,
) -> list[MovementRow]:
    """The movement journal for a period, in the order the movements happened.

    This is the ledger itself rather than the statement lines cut from it: a
    movement that was never put on a statement still belongs in the journal,
    which is what makes it the record to reconcile against.
    """
    rows = connection.execute(
        """
        SELECT m.id AS movement_id, m.occurred_on, m.kind, t.code AS type_code,
               m.quantity, f.code AS from_party, o.code AS to_party,
               a.name AS actor_name, m.reference, m.note
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        JOIN actors AS a ON a.id = m.actor_id
        LEFT JOIN parties AS f ON f.id = m.from_party_id
        LEFT JOIN parties AS o ON o.id = m.to_party_id
        WHERE m.occurred_on BETWEEN :period_start AND :period_end
          AND (
              :party_id IS NULL
              OR m.from_party_id = :party_id
              OR m.to_party_id = :party_id
          )
        ORDER BY m.occurred_on, m.recorded_at, m.id
        """,
        {
            "period_start": to_iso_date(period_start),
            "period_end": to_iso_date(period_end),
            "party_id": party_id,
        },
    ).fetchall()
    return [
        MovementRow(
            movement_id=str(row["movement_id"]),
            occurred_on=date.fromisoformat(str(row["occurred_on"])),
            kind=str(row["kind"]),
            type_code=str(row["type_code"]),
            quantity=int(row["quantity"]),
            from_party=str(row["from_party"] or ""),
            to_party=str(row["to_party"] or ""),
            actor_name=str(row["actor_name"]),
            reference=str(row["reference"] or ""),
            note=str(row["note"] or ""),
        )
        for row in rows
    ]


# Every table that holds the operator's own data. The registry tables that the
# tool maintains for itself (schema_migrations, sequences) are left out: they
# describe the file, not the business, and a restore rebuilds them.
LEDGER_TABLES = (
    "actors",
    "parties",
    "container_types",
    "deposit_rates",
    "party_rates",
    "containers",
    "movements",
    "movement_containers",
    "deposit_holdings",
    "holding_consumptions",
    "pool_balances",
    "statements",
    "statement_lines",
    "statement_disputes",
    "settlements",
    "count_sessions",
    "count_lines",
    "aged_loss_runs",
    "closed_periods",
    "reservations",
    "settings",
    "audit_events",
)


def ledger_document(
    connection: sqlite3.Connection, *, exported_at: str, schema_version: int
) -> dict[str, Any]:
    """The whole ledger as one JSON object, table by table.

    This is what an auditor or a migration asks for: every row, in a shape a
    spreadsheet and a script can both read, with the schema version that gives
    the columns their meaning.
    """
    tables: dict[str, list[dict[str, Any]]] = {}
    for table in LEDGER_TABLES:
        sql = f"SELECT * FROM {table} ORDER BY rowid"
        rows = connection.execute(sql).fetchall()
        tables[table] = [dict(row) for row in rows]
    return {
        "format": "tarekeep-ledger",
        "schema_version": schema_version,
        "exported_at": exported_at,
        "counts": {table: len(rows) for table, rows in tables.items()},
        "tables": tables,
    }
