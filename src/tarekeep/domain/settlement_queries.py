"""What the deposit cash says: the position, the period, and the corrections.

The writes - recording a settlement and correcting one - live in
:mod:`tarekeep.domain.settlements`; this module answers the questions the commands and
the reports ask about the money already recorded. Both are reachable from
``settlements``, which is the door the command layer has always used.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import exposure_cents, liability_as_of
from tarekeep.errors import NotFoundError
from tarekeep.spec.models import Settlement

COLLECTED = "collected"
REFUNDED = "refunded"


@dataclass(frozen=True)
class CashPosition:
    """What the operator holds for one party, and what it still owes."""

    party_id: str
    collected_cents: int
    refunded_cents: int
    liability_cents: int
    forfeited_cents: int = 0

    @property
    def held_cents(self) -> int:
        """The cash the operator is sitting on for this party."""
        return self.collected_cents - self.refunded_cents - self.forfeited_cents

    @property
    def difference_cents(self) -> int:
        """Held less owed: negative means more deposit is owed than is held."""
        return self.held_cents - self.liability_cents

    def payload(self) -> dict[str, object]:
        return {
            "party_id": self.party_id,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "forfeited_cents": self.forfeited_cents,
            "held_cents": self.held_cents,
            "liability_cents": self.liability_cents,
            "difference_cents": self.difference_cents,
        }


def cash_held(connection: sqlite3.Connection, *, party_id: str) -> int:
    """Deposit money the operator holds for a party, as recorded.

    This is the position's own number, not a second sum of the same rows: the
    refund guard and the report a month-end reads have to agree by construction.
    """
    return position(connection, party_id=party_id).held_cents


def require(connection: sqlite3.Connection, settlement_id: str) -> Settlement:
    """One settlement by id, or a typed not-found."""
    row = connection.execute("SELECT * FROM settlements WHERE id = ?", (settlement_id,)).fetchone()
    if row is None:
        raise NotFoundError(
            "no settlement matches that id",
            code="settlement.not_found",
            settlement_id=settlement_id,
        )
    return _settlement(row)


def _settlement(row: sqlite3.Row) -> Settlement:
    return Settlement(
        id=str(row["id"]),
        party_id=str(row["party_id"]),
        kind=str(row["kind"]),
        amount_cents=int(row["amount_cents"]),
        occurred_on=date.fromisoformat(str(row["occurred_on"])),
        reference=None if row["reference"] is None else str(row["reference"]),
        note=None if row["note"] is None else str(row["note"]),
        method=None if row["method"] is None else str(row["method"]),
        reverses_settlement_id=(
            None if row["reverses_settlement_id"] is None else str(row["reverses_settlement_id"])
        ),
    )


def settlements(
    connection: sqlite3.Connection,
    *,
    party_id: str | None = None,
    period_start: date | None = None,
    period_end: date | None = None,
    live_only: bool = False,
) -> list[Settlement]:
    """Settlements oldest first, optionally for one party and one period."""
    conditions: list[str] = []
    parameters: list[object] = []
    if party_id is not None:
        conditions.append("party_id = ?")
        parameters.append(party_id)
    if period_start is not None:
        conditions.append("occurred_on >= ?")
        parameters.append(to_iso_date(period_start))
    if period_end is not None:
        conditions.append("occurred_on <= ?")
        parameters.append(to_iso_date(period_end))
    if live_only:
        conditions.append(live_settlement("settlements", "?"))
        cutoff = period_end and to_iso_date(period_end)
        parameters.extend([cutoff, cutoff])
    where = "" if not conditions else "WHERE " + " AND ".join(conditions)
    rows = connection.execute(
        f"SELECT * FROM settlements {where} ORDER BY occurred_on, id",
        tuple(parameters),
    ).fetchall()
    return [_settlement(row) for row in rows]


def position(
    connection: sqlite3.Connection, *, party_id: str, on: date | None = None
) -> CashPosition:
    """The customer's credit after refunds and forfeitures, beside stock still out."""
    row = connection.execute(
        f"SELECT * FROM ({CASH_BALANCES}) WHERE party_id = :party",
        {"on": on and to_iso_date(on), "party": party_id},
    ).fetchone()
    liability = (
        exposure_cents(connection, party_id=party_id)
        if on is None
        else sum(
            value
            for (owner, _), (_, value) in liability_as_of(connection, on=on).items()
            if owner == party_id
        )
    )
    return CashPosition(
        party_id=party_id,
        collected_cents=int(row["collected"]) if row else 0,
        refunded_cents=int(row["refunded"]) if row else 0,
        forfeited_cents=int(row["forfeited"]) if row else 0,
        liability_cents=liability,
    )


def positions_as_of(connection: sqlite3.Connection, *, on: date) -> dict[str, CashPosition]:
    """Read the whole depot once, including accounts with stock only or money only."""
    owed: dict[str, int] = {}
    for (owner, _), (_, value) in liability_as_of(connection, on=on).items():
        owed[owner] = owed.get(owner, 0) + value
    positions: dict[str, CashPosition] = {}
    for row in connection.execute(CASH_BALANCES, {"on": to_iso_date(on)}):
        owner = str(row["party_id"])
        positions[owner] = CashPosition(
            party_id=owner,
            collected_cents=int(row["collected"]),
            refunded_cents=int(row["refunded"]),
            forfeited_cents=int(row["forfeited"]),
            liability_cents=owed.pop(owner, 0),
        )
    for owner, value in owed.items():
        positions[owner] = CashPosition(owner, 0, 0, value)
    return positions


def cash_held_as_of(
    connection: sqlite3.Connection, *, on: date, party_id: str | None = None
) -> int:
    """Credit remaining on a day, including parties whose last lot has closed."""
    total = connection.execute(
        f"""SELECT COALESCE(SUM(held), 0) FROM ({CASH_BALANCES})
            WHERE :party IS NULL OR party_id = :party""",
        {"on": to_iso_date(on), "party": party_id},
    ).fetchone()[0]
    return int(total)


def forfeited_as_of(
    connection: sqlite3.Connection, *, on: date, party_id: str | None = None
) -> int:
    """The depot's share, net of any losses recovered by that day."""
    return int(
        connection.execute(
            """SELECT COALESCE(SUM(amount_cents), 0) FROM deposit_forfeitures
           WHERE occurred_on <= :on AND (:party IS NULL OR party_id = :party)""",
            {"on": to_iso_date(on), "party": party_id},
        ).fetchone()[0]
    )


def corrections_in(
    connection: sqlite3.Connection,
    *,
    period_start: date,
    period_end: date,
    party_id: str | None = None,
) -> list[Settlement]:
    """Every correction dated inside a period, oldest first.

    The per-party report answers "how much was corrected"; an auditor asks "show me
    each one", with the receipt it cancels and the reason somebody gave.
    """
    rows = connection.execute(
        """
        SELECT * FROM settlements
        WHERE reverses_settlement_id IS NOT NULL
          AND occurred_on >= :since AND occurred_on <= :until
          AND (:party_id IS NULL OR party_id = :party_id)
        ORDER BY occurred_on, id
        """,
        {
            "party_id": party_id,
            "since": to_iso_date(period_start),
            "until": to_iso_date(period_end),
        },
    ).fetchall()
    return [_settlement(row) for row in rows]


def period_corrections(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> dict[str, int]:
    """How much of a period's cash movement was a correction, per party.

    A correction is real money moving in the ledger and no money moving in the world:
    it cancels an entry that was wrong. An accountant reading the period has to see it
    apart from a refund, which is cash handed back to a customer.
    """
    rows = connection.execute(
        """
        SELECT party_id, COALESCE(SUM(amount_cents), 0) AS corrected
        FROM settlements
        WHERE reverses_settlement_id IS NOT NULL
          AND occurred_on >= :period_start AND occurred_on <= :period_end
        GROUP BY party_id
        """,
        {"period_start": to_iso_date(period_start), "period_end": to_iso_date(period_end)},
    ).fetchall()
    return {str(row["party_id"]): int(row["corrected"]) for row in rows}


def period_totals(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> list[tuple[str, str, int, int]]:
    """Cash in and out per party for a period: code, id, collected, refunded."""
    rows = connection.execute(
        f"""
        SELECT p.code AS party_code, p.id AS party_id,
               COALESCE(SUM(CASE WHEN {live_collected("s", ":period_end")}
                   THEN s.amount_cents ELSE 0 END), 0)
                   AS collected,
               COALESCE(SUM(CASE WHEN {live_refunded("s", ":period_end")}
                   THEN s.amount_cents ELSE 0 END), 0)
                   AS refunded
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.occurred_on >= :period_start AND s.occurred_on <= :period_end
        GROUP BY p.id, p.code
        ORDER BY collected DESC, refunded DESC, p.code
        """,
        {
            "period_start": to_iso_date(period_start),
            "period_end": to_iso_date(period_end),
        },
    ).fetchall()
    return [
        (str(row["party_code"]), str(row["party_id"]), int(row["collected"]), int(row["refunded"]))
        for row in rows
    ]


def live_settlement(alias: str, through: str = "NULL", *, receipt: bool = False) -> str:
    """Keep original receipts until their correction day. Pass a bound SQL date marker."""
    cutoff = (
        "(correction.occurred_on < :on OR (correction.occurred_on = :on AND correction.id <= :id))"
        if receipt
        else f"({through} IS NULL OR correction.occurred_on <= {through})"
    )
    return (
        f"{alias}.reverses_settlement_id IS NULL AND NOT EXISTS ("
        f"SELECT 1 FROM settlements AS correction"
        f" WHERE correction.reverses_settlement_id = {alias}.id"
        f" AND {cutoff})"
    )


def live_collected(alias: str, through: str = "NULL") -> str:
    """Money actually received, excluding corrections on both sides."""
    return f"{alias}.kind = 'collected' AND {live_settlement(alias, through)}"


def live_refunded(alias: str, through: str = "NULL") -> str:
    """Money actually handed back, on the same basis as collections."""
    return f"{alias}.kind = 'refunded' AND {live_settlement(alias, through)}"


# Both streams are dated. A recovery restores customer credit without inventing a receipt.
CASH_BALANCES = f"""
    SELECT party_id, SUM(collected) AS collected, SUM(refunded) AS refunded,
           SUM(forfeited) AS forfeited, SUM(collected - refunded - forfeited) AS held
    FROM (
        SELECT s.party_id,
               CASE WHEN s.kind = 'collected' THEN s.amount_cents ELSE 0 END AS collected,
               CASE WHEN s.kind = 'refunded' THEN s.amount_cents ELSE 0 END AS refunded,
               0 AS forfeited
        FROM settlements AS s
        WHERE (:on IS NULL OR s.occurred_on <= :on) AND {live_settlement("s", ":on")}
        UNION ALL
        SELECT party_id, 0, 0, amount_cents FROM deposit_forfeitures
        WHERE :on IS NULL OR occurred_on <= :on
    ) GROUP BY party_id
"""
