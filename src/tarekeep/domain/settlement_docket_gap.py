"""Money that moved with nothing written down to match it against.

A settlement is the depot's word that cash changed hands. The docket number is what a bank statement
is matched to, and a receipt without one is a row somebody has to defend from memory at the audit.
This reads the settlements in a period with no reference, grouped by customer, so the paperwork is
chased while the people who took the money still remember it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_settlement


@dataclass(frozen=True)
class DocketGap:
    """One customer with receipts that carry no docket."""

    party_code: str
    party_name: str
    receipts: int
    cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "receipts": self.receipts,
            "cents": self.cents,
        }


def settlement_docket_gaps(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[DocketGap, ...]:
    """Customers whose receipts in the period have no docket, the most money first."""
    rows = connection.execute(
        f"""
        SELECT p.code, p.name, COUNT(*), SUM(s.amount_cents)
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.occurred_on >= :since AND s.occurred_on <= :until
          AND {live_settlement("s", ":until")}
          AND (s.reference IS NULL OR TRIM(s.reference) = '')
        GROUP BY p.id
        ORDER BY SUM(s.amount_cents) DESC, p.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        DocketGap(
            party_code=str(row[0]),
            party_name=str(row[1]),
            receipts=int(row[2]),
            cents=int(row[3]),
        )
        for row in rows
    )
