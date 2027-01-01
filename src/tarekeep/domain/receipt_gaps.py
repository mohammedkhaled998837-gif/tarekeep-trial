"""Deposit money written down without the receipt that backs it.

A settlement says cash moved; the reference is what lets anybody find it again in a
bank statement or a receipt book. A month-end tie-out starts by looking for the ones
with nothing to check against, and the useful version of that list names the party,
the amount and how long the gap has been open.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_settlement


@dataclass(frozen=True)
class ReceiptGap:
    """One settlement with no receipt reference behind it."""

    settlement_id: str
    party_code: str
    party_name: str
    kind: str
    amount_cents: int
    occurred_on: date
    note: str | None

    def age_days(self, on: date) -> int:
        """How long the receipt has been missing."""
        return (on - self.occurred_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "settlement": self.settlement_id,
            "party": self.party_code,
            "name": self.party_name,
            "kind": self.kind,
            "amount_cents": self.amount_cents,
            "occurred_on": self.occurred_on.isoformat(),
            "days": self.age_days(on),
            "note": self.note,
        }


@dataclass(frozen=True)
class ReceiptGapReading:
    """Every settlement in the stretch, and the ones missing a reference."""

    since: date
    until: date
    total_count: int
    total_cents: int
    gaps: tuple[ReceiptGap, ...]

    @property
    def gap_cents(self) -> int:
        """What the unreferenced settlements come to."""
        return sum(gap.amount_cents for gap in self.gaps)


def receipt_gaps(connection: sqlite3.Connection, *, since: date, until: date) -> ReceiptGapReading:
    """Read the settlements between two days and pull out the ones with no reference."""
    bounds = {"since": to_iso_date(since), "until": to_iso_date(until)}
    total = connection.execute(
        f"""
        SELECT COUNT(*), COALESCE(SUM(amount_cents), 0)
        FROM settlements
        WHERE occurred_on >= :since AND occurred_on <= :until
          AND {live_settlement("settlements", ":until")}
        """,
        bounds,
    ).fetchone()
    rows = connection.execute(
        f"""
        SELECT s.id, p.code, p.name, s.kind, s.amount_cents, s.occurred_on, s.note
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.occurred_on >= :since AND s.occurred_on <= :until
          AND {live_settlement("s", ":until")}
          AND (s.reference IS NULL OR TRIM(s.reference) = '')
        ORDER BY s.amount_cents DESC, s.occurred_on, p.code
        """,
        bounds,
    ).fetchall()
    gaps = tuple(
        ReceiptGap(
            settlement_id=str(row[0]),
            party_code=str(row[1]),
            party_name=str(row[2]),
            kind=str(row[3]),
            amount_cents=int(row[4]),
            occurred_on=date.fromisoformat(str(row[5])),
            note=None if row[6] is None else str(row[6]),
        )
        for row in rows
    )
    return ReceiptGapReading(
        since=since,
        until=until,
        total_count=int(total[0]),
        total_cents=int(total[1]),
        gaps=gaps,
    )
