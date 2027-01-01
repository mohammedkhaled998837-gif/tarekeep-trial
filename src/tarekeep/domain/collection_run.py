"""The list a collector works through, in the order to work it.

Chasing money is not one report: it is the parties who owe deposit and have not paid lately,
biggest gap first, with what they hold and when they last paid. This reads that list, so a
morning of calls starts from the ledger instead of from whoever shouted loudest.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.settlement_queries import cash_held_as_of, live_collected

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

    @property
    def gap_cents(self) -> int:
        """What is owed less what has been paid: the money to collect."""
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
        }


def collection_run(
    connection: sqlite3.Connection, *, today: date, over_days: int = 0
) -> list[CollectionTarget]:
    """Parties owing deposit whose last payment is at least ``over_days`` old, biggest first.

    A payment is money that stayed with the depot: a receipt corrected afterwards was not a
    payment, so a party whose only receipt was taken back is chased from their older one, or
    from never paying at all, rather than being left off the run as if they had paid.
    """
    owed: dict[str, int] = {}
    for (party_id, _type_id), (_quantity, value) in liability_as_of(connection, on=today).items():
        owed[party_id] = owed.get(party_id, 0) + value
    rows = connection.execute(
        f"""
        SELECT p.id, p.code, p.name, p.phone, p.email,
               (SELECT MAX(s.occurred_on) FROM settlements AS s
                 WHERE s.party_id = p.id AND s.occurred_on <= :on AND {live_collected("s", ":on")})
        FROM parties AS p
        WHERE p.active = 1
        ORDER BY p.code
        """,
        {"on": today.isoformat()},
    ).fetchall()
    out: list[CollectionTarget] = []
    for row in rows:
        party_id = str(row[0])
        owed_cents = owed.get(party_id, 0)
        if owed_cents <= 0:
            continue
        cash = cash_held_as_of(connection, on=today, party_id=party_id)
        last_paid = None if row[5] is None else parse_iso_date(str(row[5])[:10], field="last_paid")
        days = NEVER_PAID if last_paid is None else (today - last_paid).days
        if days < over_days:
            continue
        target = CollectionTarget(
            party_code=str(row[1]),
            party_name=str(row[2]),
            owed_cents=owed_cents,
            cash_cents=cash,
            last_paid=last_paid,
            days_since=days,
            phone=None if row[3] is None else str(row[3]),
            email=None if row[4] is None else str(row[4]),
        )
        if target.gap_cents <= 0:
            continue
        out.append(target)
    out.sort(key=lambda item: (-item.gap_cents, -item.days_since, item.party_code))
    return out
