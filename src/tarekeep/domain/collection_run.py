"""The list a collector works through, in the order to work it.

Chasing money is not one report: it is the parties who owe deposit and have not paid lately,
biggest gap first, with what they hold and when they last paid. This reads that list, so a
morning of calls starts from the ledger instead of from whoever shouted loudest. Money lost
with the stock is owed too, so a customer who holds nothing any more can still be on it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.settlement_queries import live_collected, positions_as_of

NEVER_PAID = 10_000


@dataclass(frozen=True)
class CollectionTarget:
    """One party to chase, with what it owes and when it last paid."""

    party_code: str
    party_name: str
    owed_cents: int
    cash_cents: int
    last_paid: date | None
    days_since: int
    phone: str | None
    email: str | None
    active: bool = True

    @property
    def gap_cents(self) -> int:
        """What is owed less what is still held of the payments: the money to collect."""
        return self.owed_cents - self.cash_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "owed_cents": self.owed_cents,
            "cash_cents": self.cash_cents,
            "gap_cents": self.gap_cents,
            "last_paid": None if self.last_paid is None else to_iso_date(self.last_paid),
            "days_since": self.days_since,
            "phone": self.phone,
            "email": self.email,
            "active": self.active,
        }


def collection_run(
    connection: sqlite3.Connection, *, today: date, over_days: int = 0
) -> list[CollectionTarget]:
    """Parties owing deposit whose last payment is at least ``over_days`` old, biggest first.

    A payment is money that stayed with the depot: a receipt corrected afterwards was not a
    payment, so a party whose only receipt was taken back is chased from their older one, or
    from never paying at all, rather than being left off the run as if they had paid.

    The gap alone decides who is listed. Stock that was lost is no longer out, but its
    deposit went to the depot, and an account switched off with that debt still owes it.
    """
    accounts = positions_as_of(connection, on=today)
    rows = connection.execute(
        f"""
        SELECT p.id, p.code, p.name, p.phone, p.email, p.active,
               (SELECT MAX(s.occurred_on) FROM settlements AS s
                 WHERE s.party_id = p.id AND s.occurred_on <= :on AND {live_collected("s", ":on")})
        FROM parties AS p
        ORDER BY p.code
        """,
        {"on": today.isoformat()},
    ).fetchall()
    out: list[CollectionTarget] = []
    for row in rows:
        account = accounts.get(str(row[0]))
        if account is None or account.difference_cents >= 0:
            continue
        last_paid = None if row[6] is None else parse_iso_date(str(row[6])[:10], field="last_paid")
        days = NEVER_PAID if last_paid is None else (today - last_paid).days
        if days < over_days:
            continue
        out.append(
            CollectionTarget(
                party_code=str(row[1]),
                party_name=str(row[2]),
                owed_cents=account.liability_cents,
                cash_cents=account.held_cents,
                last_paid=last_paid,
                days_since=days,
                phone=None if row[3] is None else str(row[3]),
                email=None if row[4] is None else str(row[4]),
                active=bool(row[5]),
            )
        )
    out.sort(key=lambda item: (-item.gap_cents, -item.days_since, item.party_code))
    return out
