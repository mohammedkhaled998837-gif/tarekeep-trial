"""How long the deposit the depot holds would take to pay back.

The payables report says what is owed and for how long; this asks the other question a depot
owner asks before a bad month: at the pace refunds have actually been going out, how many days
would the money in hand last. A customer whose deposit is worth a fortnight of refunds is not
the same risk as one worth two years of them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import CASH_BALANCES, live_refunded


@dataclass(frozen=True)
class PartyRunway:
    """One customer's deposit in hand against the refunds that have gone out."""

    party_code: str
    party_name: str
    held_cents: int
    refunded_cents: int
    window_days: int

    @property
    def pace_cents(self) -> int:
        """Refund money that left per day over the window."""
        return self.refunded_cents // self.window_days if self.window_days else 0

    @property
    def runway_days(self) -> int | None:
        """Days the held deposit covers at that pace, or nothing when it has been quiet."""
        pace = self.pace_cents
        if pace <= 0:
            return None
        return self.held_cents // pace

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "held_cents": self.held_cents,
            "refunded_cents": self.refunded_cents,
            "window_days": self.window_days,
            "pace_cents": self.pace_cents,
            "runway_days": self.runway_days,
        }


def refund_runways(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[PartyRunway, ...]:
    """Customers holding deposit or taking refunds, the shortest runway first.

    Read credit at the end of the window and real refunds during the window.
    """
    window_days = (until - since).days + 1
    rows = connection.execute(
        f"""
        SELECT p.code, p.name, held.held, COALESCE(paid.cents, 0)
        FROM parties AS p
        JOIN ({CASH_BALANCES}) AS held ON held.party_id = p.id
        LEFT JOIN (
            SELECT party_id, SUM(amount_cents) AS cents
            FROM settlements
            WHERE {live_refunded("settlements", ":until")}
              AND occurred_on >= :since AND occurred_on <= :until
            GROUP BY party_id
        ) AS paid ON paid.party_id = p.id
        WHERE held.held > 0 OR COALESCE(paid.cents, 0) > 0
        """,
        {"on": to_iso_date(until), "since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        PartyRunway(
            party_code=str(row[0]),
            party_name=str(row[1]),
            held_cents=int(row[2]),
            refunded_cents=int(row[3]),
            window_days=window_days,
        )
        for row in rows
    ]
    out.sort(
        key=lambda item: (
            item.runway_days is None,
            item.runway_days if item.runway_days is not None else 0,
            item.party_code,
        )
    )
    return tuple(out)
