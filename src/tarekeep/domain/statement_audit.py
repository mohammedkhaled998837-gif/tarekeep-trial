"""Reconciling issued statements against the lines behind them.

A statement is a document someone reconciled against, so its totals have to be
the sum of what it shows. This module is the audit side of that promise; the
writing lives in :mod:`tarekeep.domain.statements`.
"""

from __future__ import annotations

import sqlite3

from tarekeep.domain.statement_ledger import bucket_for
from tarekeep.money import format_cents
from tarekeep.spec.enums import MovementKind


def statements_add_up(connection: sqlite3.Connection) -> tuple[int, tuple[str, ...]]:
    """Every statement's totals must equal the lines it stores.

    A statement is a document someone reconciled against, so a total that
    disagrees with its own lines is worse than a wrong number: the reader cannot
    tell which of the two to believe.

    Which column a line belongs in is decided by
    :func:`tarekeep.domain.statement_ledger.bucket_for`, the same function the
    statement is built with. An audit that carries its own copy of that rule reports
    a correct statement as broken the first time a transfer or a damage appears in
    one.
    """
    rows = connection.execute(
        """
        SELECT s.id AS id, s.party_id AS party_id,
               s.opening_value_cents, s.issued_value_cents, s.refunded_value_cents,
               s.forfeited_value_cents, s.closing_value_cents,
               l.kind AS kind, l.value_cents AS value_cents,
               m.to_party_id AS to_party_id
        FROM statements AS s
        LEFT JOIN statement_lines AS l ON l.statement_id = s.id
        LEFT JOIN movements AS m ON m.id = l.movement_id
        ORDER BY s.id
        """
    ).fetchall()
    stored: dict[str, dict[str, int]] = {}
    totals: dict[str, dict[str, int]] = {}
    for row in rows:
        statement_id = str(row["id"])
        party_id = str(row["party_id"])
        stored.setdefault(
            statement_id,
            {
                "opening": int(row["opening_value_cents"]),
                "issued": int(row["issued_value_cents"]),
                "refunded": int(row["refunded_value_cents"]),
                "forfeited": int(row["forfeited_value_cents"]),
                "closing": int(row["closing_value_cents"]),
            },
        )
        bucket_totals = totals.setdefault(
            statement_id, {"issued": 0, "refunded": 0, "forfeited": 0}
        )
        if row["kind"] is None:
            continue
        kind = MovementKind(str(row["kind"]))
        bucket = bucket_for(kind, incoming=row["to_party_id"] == party_id)
        if bucket is not None:
            bucket_totals[bucket] += int(row["value_cents"])
    failures: list[str] = []
    for statement_id, figures in stored.items():
        for name in ("issued", "refunded", "forfeited"):
            if figures[name] != totals[statement_id][name]:
                failures.append(
                    f"statement {statement_id}: {name} says {format_cents(figures[name])} "
                    f"but its lines sum to {format_cents(totals[statement_id][name])}"
                )
        if (
            figures["opening"] + figures["issued"] - figures["refunded"] - figures["forfeited"]
            != figures["closing"]
        ):
            failures.append(
                f"statement {statement_id}: opening {format_cents(figures['opening'])} "
                f"plus issued {format_cents(figures['issued'])} "
                f"less refunded {format_cents(figures['refunded'])} "
                f"and forfeited {format_cents(figures['forfeited'])} "
                f"is not closing {format_cents(figures['closing'])}"
            )
    return len(stored), tuple(failures)
