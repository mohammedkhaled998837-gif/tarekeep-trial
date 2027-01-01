"""Money the depot is sitting on for customers it no longer hears from.

A customer pays a deposit, stops coming, and their money stays on the books: the depot cannot
spend it and the customer has forgotten it. The refund reports list what is refundable today;
this reads the ones where nothing at all has moved for a long time, so the money can be handed
back or written to the customer's account instead of sitting there for years.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.movement_records import live_movement
from tarekeep.domain.settlement_queries import cash_held_as_of, live_collected

NEVER_MOVED = 10_000


@dataclass(frozen=True)
class DormantCash:
    """One quiet customer still holding deposit money with the depot."""

    party_code: str
    party_name: str
    cash_cents: int
    last_moved: date | None
    days_quiet: int
    phone: str | None
    email: str | None

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "cash_cents": self.cash_cents,
            "last_moved": None if self.last_moved is None else to_iso_date(self.last_moved),
            "days_quiet": self.days_quiet,
            "phone": self.phone,
            "email": self.email,
        }


def dormant_cash(
    connection: sqlite3.Connection, *, today: date, over_days: int = 180
) -> list[DormantCash]:
    """Customers holding cash with nothing recorded for ``over_days``, the biggest first."""
    rows = connection.execute(
        f"""
        SELECT p.id, p.code, p.name, p.phone, p.email,
               (SELECT MAX(s.occurred_on) FROM settlements AS s
                 WHERE s.party_id = p.id AND s.occurred_on <= :on AND {live_collected("s", ":on")}),
               (SELECT MAX(m.occurred_on) FROM movements AS m
                 WHERE (m.from_party_id = p.id OR m.to_party_id = p.id)
                   AND m.occurred_on <= :on AND {live_movement("m", ":on")})
        FROM parties AS p
        WHERE p.active = 1
        ORDER BY p.code
        """,
        {"on": today.isoformat()},
    ).fetchall()
    out: list[DormantCash] = []
    for row in rows:
        cash = cash_held_as_of(connection, on=today, party_id=str(row[0]))
        if cash <= 0:
            continue
        stamps = [
            parse_iso_date(str(value)[:10], field="last_moved")
            for value in (row[5], row[6])
            if value is not None
        ]
        last_moved = max(stamps) if stamps else None
        days = NEVER_MOVED if last_moved is None else (today - last_moved).days
        if days < over_days:
            continue
        out.append(
            DormantCash(
                party_code=str(row[1]),
                party_name=str(row[2]),
                cash_cents=cash,
                last_moved=last_moved,
                days_quiet=days,
                phone=None if row[3] is None else str(row[3]),
                email=None if row[4] is None else str(row[4]),
            )
        )
    out.sort(key=lambda item: (-item.cash_cents, -item.days_quiet, item.party_code))
    return out
