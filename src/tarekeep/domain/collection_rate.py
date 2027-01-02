"""How much of the deposit charged in a period was actually collected.

An issue charges the customer's deposit account. Whether the money arrived is a separate
fact, written down as a settlement. A depot that issues confidently and collects slowly
carries a growing number it cannot spend, and nothing in the exposure report says so: this
puts the two sides of the period side by side and reads the ratio between them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import ISSUE_ENTRIES
from tarekeep.domain.settlement_queries import live_collected, live_refunded


@dataclass(frozen=True)
class CollectionReading:
    """Deposit charged in a period against the cash that came in over it."""

    since: date
    until: date
    charged_cents: int
    collected_cents: int
    refunded_cents: int
    parties_charged: int
    parties_paid: int

    @property
    def net_collected_cents(self) -> int:
        """What came in less what went back."""
        return self.collected_cents - self.refunded_cents

    @property
    def rate(self) -> float:
        """The share of the period's charge the period's collections covered."""
        if self.charged_cents <= 0:
            return 1.0 if self.collected_cents else 0.0
        return self.collected_cents / self.charged_cents

    def payload(self) -> dict[str, object]:
        """The reading as the JSON surface shows it."""
        return {
            "since": to_iso_date(self.since),
            "until": to_iso_date(self.until),
            "charged_cents": self.charged_cents,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "net_collected_cents": self.net_collected_cents,
            "rate": round(self.rate, 4),
            "parties_charged": self.parties_charged,
            "parties_paid": self.parties_paid,
        }


def collection_rate(
    connection: sqlite3.Connection, *, since: date, until: date
) -> CollectionReading:
    """Read the deposit charged and the cash collected between two days.

    The charge is the deposit rate on each holding opened in the period, times the quantity
    issued: that is what the ledger says the customer owes for what went out that day. An
    issue of an earlier month put right in this one counts here with the difference alone.

    A customer counts as having paid when money they brought stayed with the depot: a receipt
    that was corrected afterwards did not, so the rate does not credit them with it.
    """
    charged, parties_charged = connection.execute(
        f"""
        SELECT COALESCE(SUM(cents), 0), COALESCE(SUM(dockets > 0 OR cents > 0), 0) FROM (
            SELECT SUM(value_cents) AS cents, SUM(issues) AS dockets FROM ({ISSUE_ENTRIES})
            WHERE occurred_on >= ?1 AND occurred_on <= ?2 GROUP BY party_id
        )
        """,
        (to_iso_date(since), to_iso_date(until)),
    ).fetchone()
    collected, refunded, parties_paid = connection.execute(
        f"""
        SELECT COALESCE(
                   SUM(CASE WHEN {live_collected("settlements", "?2")}
                       THEN amount_cents ELSE 0 END), 0),
               COALESCE(
                   SUM(CASE WHEN {live_refunded("settlements", "?2")}
                       THEN amount_cents ELSE 0 END), 0),
               COUNT(DISTINCT CASE WHEN {live_collected("settlements", "?2")}
                                   THEN party_id END)
        FROM settlements
        WHERE occurred_on >= ?1 AND occurred_on <= ?2
        """,
        (to_iso_date(since), to_iso_date(until)),
    ).fetchone()
    return CollectionReading(
        since=since,
        until=until,
        charged_cents=int(charged),
        collected_cents=int(collected),
        refunded_cents=int(refunded),
        parties_charged=int(parties_charged),
        parties_paid=int(parties_paid),
    )
