"""The overrides and corrections on the journal: who set a cap aside, who undid what.

An issue past a customer's cap and a correction of an earlier entry are both the tool
recording that a rule was stepped around on purpose. They are read here rather than in
the issue and return code so the list an owner asks for has one home.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class CapOverride:
    """One issue that went over a party's cap, and who said it could."""

    movement_id: str
    party_code: str
    type_code: str
    quantity: int
    occurred_on: date
    note: str
    signed_by: str


def cap_overrides(
    connection: sqlite3.Connection,
    *,
    period_start: date | None = None,
    period_end: date | None = None,
    party_id: str | None = None,
    type_id: str | None = None,
    min_quantity: int | None = None,
) -> list[CapOverride]:
    """Every issue that was let past a cap, newest first.

    The guard only means something if the times it was set aside can be read back: this is
    the list an owner asks for - who took the risk, for which customer, and why.
    """
    rows = connection.execute(
        """
        SELECT m.id AS id, m.quantity AS quantity, m.occurred_on AS occurred_on,
               m.over_cap_note AS note, p.code AS party_code, t.code AS type_code,
               a.name AS signed_by
        FROM movements AS m
        JOIN parties AS p ON p.id = m.to_party_id
        JOIN container_types AS t ON t.id = m.type_id
        LEFT JOIN actors AS a ON a.id = m.over_cap_by
        WHERE m.over_cap_note IS NOT NULL
          AND (:since IS NULL OR m.occurred_on >= :since)
          AND (:until IS NULL OR m.occurred_on <= :until)
          AND (:party_id IS NULL OR m.to_party_id = :party_id)
          AND (:type_id IS NULL OR m.type_id = :type_id)
          AND (:min_quantity IS NULL OR m.quantity >= :min_quantity)
        ORDER BY m.occurred_on DESC, m.id DESC
        """,
        {
            "since": None if period_start is None else to_iso_date(period_start),
            "until": None if period_end is None else to_iso_date(period_end),
            "party_id": party_id,
            "type_id": type_id,
            "min_quantity": min_quantity,
        },
    ).fetchall()
    return [
        CapOverride(
            movement_id=str(row["id"]),
            party_code=str(row["party_code"]),
            type_code=str(row["type_code"]),
            quantity=int(row["quantity"]),
            occurred_on=date.fromisoformat(str(row["occurred_on"])),
            note=str(row["note"]),
            signed_by=str(row["signed_by"] or "unknown"),
        )
        for row in rows
    ]


@dataclass(frozen=True)
class Reversal:
    """One movement that was corrected, and the movement that corrected it."""

    reversal_id: str
    original_id: str
    kind: str
    party_code: str
    quantity: int
    occurred_on: date
    reason: str
    signed_by: str


def reversals(
    connection: sqlite3.Connection,
    *,
    period_start: date | None = None,
    period_end: date | None = None,
    party_id: str | None = None,
) -> list[Reversal]:
    """Every correction dated inside the period, newest first.

    A reversal is the tool's own record that an entry was wrong, and a month end that does
    not show them leaves the operator reading a corrected figure with no sign that it was
    corrected.
    """
    rows = connection.execute(
        """
        SELECT r.id AS reversal_id, r.reverses_movement_id AS original_id,
               o.kind AS kind, r.quantity AS quantity, r.occurred_on AS occurred_on,
               r.note AS reason, a.name AS signed_by,
               COALESCE(p.code, f.code, 'site') AS party_code
        FROM movements AS r
        JOIN movements AS o ON o.id = r.reverses_movement_id
        LEFT JOIN actors AS a ON a.id = r.actor_id
        LEFT JOIN parties AS p ON p.id = COALESCE(r.to_party_id, r.from_party_id)
        LEFT JOIN parties AS f ON f.id = r.from_party_id
        WHERE r.reverses_movement_id IS NOT NULL
          AND (:since IS NULL OR r.occurred_on >= :since)
          AND (:until IS NULL OR r.occurred_on <= :until)
          AND (
              :party_id IS NULL
              OR r.to_party_id = :party_id
              OR r.from_party_id = :party_id
          )
        ORDER BY r.occurred_on DESC, r.id DESC
        """,
        {
            "since": None if period_start is None else to_iso_date(period_start),
            "until": None if period_end is None else to_iso_date(period_end),
            "party_id": party_id,
        },
    ).fetchall()
    return [
        Reversal(
            reversal_id=str(row["reversal_id"]),
            original_id=str(row["original_id"]),
            kind=str(row["kind"]),
            party_code=str(row["party_code"]),
            quantity=int(row["quantity"]),
            occurred_on=date.fromisoformat(str(row["occurred_on"])),
            reason=str(row["reason"] or ""),
            signed_by=str(row["signed_by"] or "unknown"),
        )
        for row in rows
    ]
