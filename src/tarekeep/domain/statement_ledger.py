"""Reading the deposit ledger: opening and closing values, and period lines.

Every number a statement shows comes from one of these three queries. They are
set-based on purpose: the balance for a period is one grouped aggregate, not a
walk over holdings in Python.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.spec.enums import MovementKind
from tarekeep.spec.models import StatementLine

# Which bucket a movement's value lands in on a statement. The direction matters:
# a transfer is issued value for the party receiving custody and refunded value for
# the one giving it up, and damage returns the deposit without the container coming
# back into service. `bucket_for` is the only place this is decided.
INCOMING_KINDS = frozenset({MovementKind.ISSUE, MovementKind.TRANSFER})
REFUND_KINDS = frozenset({MovementKind.RETURN, MovementKind.TRANSFER, MovementKind.DAMAGE})
FORFEIT_KINDS = frozenset({MovementKind.LOSS})


def bucket_for(kind: MovementKind, *, incoming: bool) -> str | None:
    """The statement column a movement of this kind belongs in, or ``None``.

    A movement that neither brings deposit in nor takes it out is not a statement
    line at all; the caller drops it.
    """
    if incoming and kind in INCOMING_KINDS:
        return "issued"
    if not incoming and kind in REFUND_KINDS:
        return "refunded"
    # A found unit carries a negative loss on the recovery day.
    if kind in FORFEIT_KINDS:
        return "forfeited"
    return None


OUTSTANDING = """
    (h.quantity_issued - COALESCE(used.consumed, 0)) * h.rate_cents
"""


@dataclass(frozen=True)
class MovementBalance:
    """A movement beside the holding rows that should mirror it."""

    movement_id: str
    kind: MovementKind
    quantity: int
    from_party_id: str | None
    to_party_id: str | None
    issued_quantity: int
    consumed_quantity: int


@dataclass(frozen=True)
class LedgerLine(StatementLine):
    """One movement as the ledger sees it, with both sides of the move.

    The statement line is the same row with the parties dropped: inheriting it
    keeps the two from drifting apart when a field is added.
    """

    from_party_id: str | None
    to_party_id: str | None


def opening_value(connection: sqlite3.Connection, *, party_id: str, before: date) -> int:
    """The deposit value outstanding the day before a period starts.

    A lot counts from the day this party took it on, not from the day the deposit
    started running: a crate issued in January and transferred in June was not on the
    receiver's books in May, and counting it there would put it in the receiver's
    opening balance and again in the transfer that brought it.
    """
    sql = (
        f"SELECT COALESCE(SUM({OUTSTANDING}), 0) FROM deposit_holdings AS h "
        "LEFT JOIN (SELECT hc.holding_id, SUM(hc.quantity) AS consumed "
        "FROM holding_consumptions AS hc JOIN movements AS m ON m.id = hc.movement_id "
        "WHERE m.occurred_on < :boundary GROUP BY hc.holding_id) AS used "
        "ON used.holding_id = h.id "
        "WHERE h.party_id = :party_id AND h.acquired_on < :boundary"
    )
    total = connection.execute(
        sql, {"party_id": party_id, "boundary": to_iso_date(before)}
    ).fetchone()[0]
    return int(total)


def period_lines(
    connection: sqlite3.Connection, *, party_id: str, period_start: date, period_end: date
) -> tuple[LedgerLine, ...]:
    """Every movement that touched a party in a period, with the money it moved.

    A transfer between two records that are one customer by now moved no money for it.
    """
    rows = connection.execute(
        """
        WITH issued AS (
            SELECT issue_movement_id AS movement_id, SUM(quantity_issued * rate_cents) AS value
            FROM deposit_holdings GROUP BY issue_movement_id
        ), consumed AS (
            SELECT hc.movement_id, SUM(hc.quantity * h.rate_cents) AS value
            FROM holding_consumptions AS hc
            JOIN deposit_holdings AS h ON h.id = hc.holding_id
            GROUP BY hc.movement_id
        )
        SELECT m.id, m.occurred_on,
               CASE WHEN original.kind = 'loss' THEN 'loss' ELSE m.kind END AS kind,
               m.type_id, m.quantity,
               CASE WHEN original.kind = 'loss' THEN -issued.value
                    ELSE COALESCE(issued.value, consumed.value, 0) END AS value_cents,
               m.from_party_id, m.to_party_id
        FROM movements AS m
        LEFT JOIN movements AS original ON original.id = m.reverses_movement_id
        LEFT JOIN issued ON issued.movement_id = m.id
        LEFT JOIN consumed ON consumed.movement_id = m.id
        WHERE (m.from_party_id = :party_id OR m.to_party_id = :party_id)
          AND m.from_party_id IS NOT m.to_party_id
          AND m.occurred_on >= :period_start AND m.occurred_on <= :period_end
        ORDER BY m.occurred_on, m.id
        """,
        {
            "party_id": party_id,
            "period_start": to_iso_date(period_start),
            "period_end": to_iso_date(period_end),
        },
    ).fetchall()
    return tuple(
        LedgerLine(
            movement_id=str(row["id"]),
            occurred_on=parse_iso_date(str(row["occurred_on"]), field="occurred_on"),
            kind=MovementKind(str(row["kind"])),
            type_id=str(row["type_id"]),
            quantity=int(row["quantity"]),
            value_cents=int(row["value_cents"]),
            from_party_id=None if row["from_party_id"] is None else str(row["from_party_id"]),
            to_party_id=None if row["to_party_id"] is None else str(row["to_party_id"]),
        )
        for row in rows
    )


def movement_balances(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> tuple[MovementBalance, ...]:
    """Every movement in a period beside the holding quantities behind it.

    A return of three kegs must consume three holdings and an issue of three
    must open three. Anything else means a movement was written without
    touching the deposit ledger, which is what the statement refuses to hide.
    """
    rows = connection.execute(
        """
        WITH issued AS (
            SELECT issue_movement_id AS movement_id, SUM(quantity_issued) AS quantity
            FROM deposit_holdings GROUP BY issue_movement_id
        ), consumed AS (
            SELECT movement_id, SUM(quantity) AS quantity
            FROM holding_consumptions GROUP BY movement_id
        )
        SELECT m.id, m.kind, m.quantity, m.from_party_id, m.to_party_id,
               COALESCE(issued.quantity, 0) AS issued_quantity,
               COALESCE(consumed.quantity, 0) AS consumed_quantity
        FROM movements AS m
        LEFT JOIN issued ON issued.movement_id = m.id
        LEFT JOIN consumed ON consumed.movement_id = m.id
        WHERE m.occurred_on >= :period_start AND m.occurred_on <= :period_end
        """,
        {"period_start": to_iso_date(period_start), "period_end": to_iso_date(period_end)},
    ).fetchall()
    return tuple(
        MovementBalance(
            movement_id=str(row["id"]),
            kind=MovementKind(str(row["kind"])),
            quantity=int(row["quantity"]),
            from_party_id=None if row["from_party_id"] is None else str(row["from_party_id"]),
            to_party_id=None if row["to_party_id"] is None else str(row["to_party_id"]),
            issued_quantity=int(row["issued_quantity"]),
            consumed_quantity=int(row["consumed_quantity"]),
        )
        for row in rows
    )
