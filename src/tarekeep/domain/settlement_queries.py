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
from tarekeep.domain.holding_queries import exposure_cents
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

    @property
    def held_cents(self) -> int:
        """The cash the operator is sitting on for this party."""
        return self.collected_cents - self.refunded_cents

    @property
    def difference_cents(self) -> int:
        """Held less owed: negative means more deposit is owed than is held."""
        return self.held_cents - self.liability_cents

    def payload(self) -> dict[str, object]:
        return {
            "party_id": self.party_id,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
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
    where = "" if not conditions else "WHERE " + " AND ".join(conditions)
    rows = connection.execute(
        f"SELECT * FROM settlements {where} ORDER BY occurred_on, id",
        tuple(parameters),
    ).fetchall()
    return [_settlement(row) for row in rows]


def position(connection: sqlite3.Connection, *, party_id: str) -> CashPosition:
    """Cash held against the deposit still owed, for one party."""
    totals = connection.execute(
        """
        SELECT COALESCE(SUM(CASE WHEN kind = :collected THEN amount_cents ELSE 0 END), 0)
                   AS collected,
               COALESCE(SUM(CASE WHEN kind = :refunded THEN amount_cents ELSE 0 END), 0)
                   AS refunded
        FROM settlements WHERE party_id = :party_id
        """,
        {"collected": COLLECTED, "refunded": REFUNDED, "party_id": party_id},
    ).fetchone()
    return CashPosition(
        party_id=party_id,
        collected_cents=int(totals["collected"]),
        refunded_cents=int(totals["refunded"]),
        liability_cents=exposure_cents(connection, party_id=party_id),
    )


def cash_held_as_of(
    connection: sqlite3.Connection, *, on: date, party_id: str | None = None
) -> int:
    """Deposit cash the operator held at the end of a day, as recorded.

    The same arithmetic the position uses, cut off at a date: a collection adds, a
    refund takes away, and a correction is one of those rows with the opposite sign,
    so a month that has been corrected reads as corrected. A settlement dated later
    than the day asked about is not part of that day's cash, which is what a closed
    month has to mean.
    """
    total = connection.execute(
        """
        SELECT COALESCE(SUM(
            CASE WHEN kind = :collected THEN amount_cents ELSE -amount_cents END
        ), 0)
        FROM settlements
        WHERE occurred_on <= :on
          AND (:party_id IS NULL OR party_id = :party_id)
        """,
        {"collected": COLLECTED, "on": to_iso_date(on), "party_id": party_id},
    ).fetchone()[0]
    return int(total)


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
        """
        SELECT p.code AS party_code, p.id AS party_id,
               COALESCE(SUM(CASE WHEN s.kind = :collected THEN s.amount_cents ELSE 0 END), 0)
                   AS collected,
               COALESCE(SUM(CASE WHEN s.kind = :refunded THEN s.amount_cents ELSE 0 END), 0)
                   AS refunded
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.occurred_on >= :period_start AND s.occurred_on <= :period_end
        GROUP BY p.id, p.code
        ORDER BY collected DESC, refunded DESC, p.code
        """,
        {
            "collected": COLLECTED,
            "refunded": REFUNDED,
            "period_start": to_iso_date(period_start),
            "period_end": to_iso_date(period_end),
        },
    ).fetchall()
    return [
        (str(row["party_code"]), str(row["party_id"]), int(row["collected"]), int(row["refunded"]))
        for row in rows
    ]


def _live_kind(alias: str, kind: str) -> str:
    """A settlement row of ``kind`` that no later row corrected, or corrected away."""
    return (
        f"{alias}.kind = '{kind}'"
        f" AND {alias}.reverses_settlement_id IS NULL"
        f" AND {alias}.id NOT IN ("
        f"SELECT c.reverses_settlement_id FROM settlements AS c"
        f" WHERE c.reverses_settlement_id IS NOT NULL)"
    )


def live_collected(alias: str) -> str:
    """The SQL that says a settlement row is money the customer actually left with us.

    A receipt is money the depot kept only if it was not corrected afterwards: a correction
    row is the opposite kind, and the receipt it reverses is still on the book with its own
    kind. Every report that asks "did this customer pay" has to read the same definition, so
    it is written once here and interpolated by the alias each query uses.
    """
    return _live_kind(alias, COLLECTED)


def live_refunded(alias: str) -> str:
    """Money handed back that was not itself a correction, and was not corrected away."""
    return _live_kind(alias, REFUNDED)
