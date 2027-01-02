"""Reconciling issued statements against the lines behind them.

A statement is a document someone reconciled against, so its totals have to be
the sum of what it shows. This module is the audit side of that promise; the
writing lives in :mod:`tarekeep.domain.statements`.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field

from tarekeep.domain.statement_ledger import bucket_for
from tarekeep.money import format_cents
from tarekeep.spec.enums import MovementKind


@dataclass
class IssuedPages:
    """Which record each page was issued to, and which records were merged since.

    A merge moves the pages of both records onto the one that survives. Both stay true
    for the record they were written for, so an audit has to know which one that was; the
    signed record does.
    """

    merges: list[tuple[int, str, str]] = field(default_factory=list)
    pages: dict[str, tuple[int, str]] = field(default_factory=dict)

    def owner(self, party_id: str, *, before: int) -> str:
        """The record that stood for a party at a position of the signed record."""
        for position, source, target in self.merges:
            if position < before and source == party_id:
                party_id = target
        return party_id

    def issued_apart(self, first: str, second: str) -> bool:
        """Whether two pages were written for two different records, before a merge."""
        if first not in self.pages or second not in self.pages:
            return False
        (_, one), (_, other) = self.pages[first], self.pages[second]
        latest = max(self.pages[first][0], self.pages[second][0])
        return self.owner(one, before=latest) != self.owner(other, before=latest)


def issued_pages(connection: sqlite3.Connection) -> IssuedPages:
    """Read the merges and the pages back from the signed record, oldest first."""
    known = IssuedPages()
    rows = connection.execute(
        "SELECT position, action, entity_id, before_json, after_json FROM audit_events "
        "WHERE action IN ('party.merge', 'statement.issue', 'statement.supersede') "
        "ORDER BY position"
    )
    for row in rows:
        position, entity = int(row["position"]), str(row["entity_id"])
        if row["action"] == "party.merge":
            source = str(json.loads(row["before_json"])["source"]["id"])
            known.merges.append((position, source, entity))
            continue
        after = json.loads(row["after_json"])
        if row["action"] == "statement.issue":
            known.pages[entity] = (position, str(after["party_id"]))
        elif entity in known.pages:
            owner = known.owner(known.pages[entity][1], before=position)
            known.pages[str(after["superseded_by"])] = (position, owner)
    return known


def transfer_sides(connection: sqlite3.Connection) -> dict[str, tuple[str, str]]:
    """The two records a transfer moved between, when a merge made them one since."""
    rows = connection.execute(
        """
        SELECT m.id, json_extract(e.after_json, '$.from_party_id') AS gave,
               json_extract(e.after_json, '$.to_party_id') AS took
        FROM movements AS m
        JOIN audit_events AS e ON e.entity_type = 'movement' AND e.entity_id = m.id
         AND e.action = 'movement.transfer'
        WHERE m.kind = 'transfer' AND m.from_party_id = m.to_party_id AND gave != took
        """
    ).fetchall()
    return {str(row["id"]): (str(row["gave"]), str(row["took"])) for row in rows}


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
               l.kind AS kind, l.value_cents AS value_cents, l.movement_id AS movement_id,
               m.to_party_id AS to_party_id
        FROM statements AS s
        LEFT JOIN statement_lines AS l ON l.statement_id = s.id
        LEFT JOIN movements AS m ON m.id = l.movement_id
        ORDER BY s.id
        """
    ).fetchall()
    sides, pages = transfer_sides(connection), issued_pages(connection)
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
        incoming = row["to_party_id"] == party_id
        if row["movement_id"] in sides and statement_id in pages.pages:
            position, owner = pages.pages[statement_id]
            incoming = pages.owner(sides[row["movement_id"]][1], before=position) == owner
        bucket = bucket_for(kind, incoming=incoming)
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
