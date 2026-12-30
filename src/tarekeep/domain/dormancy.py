"""Customers who have gone quiet.

A depot's worst leak is not a bad price, it is a customer who stopped coming six weeks ago
while forty crates of their deposit sit on the floor and nobody noticed. This reads every
active party's last sign of life - a movement or a payment - and the stock and cash still
standing against them, so the quiet ones come up before the month-end does.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.movement_records import live_movement

NEVER_SEEN = 10_000


@dataclass(frozen=True)
class QuietParty:
    """One party with nothing recorded for a stretch of days."""

    party_code: str
    party_name: str
    last_seen: date | None
    days_quiet: int
    containers_out: int
    cash_cents: int
    phone: str | None
    email: str | None

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "last_seen": None if self.last_seen is None else to_iso_date(self.last_seen),
            "days_quiet": self.days_quiet,
            "containers_out": self.containers_out,
            "cash_cents": self.cash_cents,
            "phone": self.phone,
            "email": self.email,
        }


_READ = f"""
    SELECT p.code, p.name, p.phone, p.email,
           (SELECT MAX(m.occurred_on) FROM movements AS m
             WHERE (m.from_party_id = p.id OR m.to_party_id = p.id)
               AND {live_movement("m")}) AS last_moved,
           (SELECT MAX(s.occurred_on) FROM settlements AS s WHERE s.party_id = p.id) AS last_paid,
           (SELECT COALESCE(SUM(h.quantity_outstanding), 0) FROM deposit_holdings AS h
             WHERE h.party_id = p.id) AS out_held,
           (SELECT COALESCE(SUM(b.quantity), 0) FROM pool_balances AS b
             WHERE b.party_id = p.id) AS pooled,
           (SELECT COALESCE(SUM(CASE WHEN s.kind = 'collected' THEN s.amount_cents
                                     ELSE -s.amount_cents END), 0)
              FROM settlements AS s WHERE s.party_id = p.id) AS cash
    FROM parties AS p
    WHERE p.active = 1
    ORDER BY p.code
"""


@dataclass(frozen=True)
class BigAccount:
    """One customer's share of what the depot is carrying."""

    party_code: str
    party_name: str
    containers_out: int
    cash_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "containers_out": self.containers_out,
            "cash_cents": self.cash_cents,
        }


def biggest_accounts(
    connection: sqlite3.Connection,
    *,
    limit: int = 10,
    by: str = "containers",
    tag: str | None = None,
) -> list[BigAccount]:
    """The customers carrying the most stock, or the most deposit, right now.

    "Who are we actually working for" is the first question a depot asks when it has to
    decide where to spend a day, and it is not answered by the customer list, which is in
    code order. Only parties holding something are counted.
    """
    if by not in ("containers", "cash"):
        raise ValueError("by must be 'containers' or 'cash'")
    order = (
        "containers_out DESC, cash DESC"
        if by == "containers"
        else ("cash DESC, containers_out DESC")
    )
    rows = connection.execute(
        f"""
        SELECT p.code, p.name,
               (SELECT COALESCE(SUM(h.quantity_outstanding), 0) FROM deposit_holdings AS h
                 WHERE h.party_id = p.id) AS containers_out,
               (SELECT COALESCE(SUM(CASE WHEN s.kind = 'collected' THEN s.amount_cents
                                         ELSE -s.amount_cents END), 0)
                  FROM settlements AS s WHERE s.party_id = p.id) AS cash
        FROM parties AS p
        WHERE p.active = 1
          AND (:tag IS NULL OR p.id IN (SELECT party_id FROM party_tags WHERE tag = :tag))
        ORDER BY {order}
        LIMIT :limit
        """,
        {
            "limit": max(1, limit),
            "tag": None if tag is None or not tag.strip() else " ".join(tag.split()).lower(),
        },
    ).fetchall()
    return [
        BigAccount(
            party_code=str(row[0]),
            party_name=str(row[1]),
            containers_out=int(row[2]),
            cash_cents=int(row[3]),
        )
        for row in rows
        if int(row[2]) or int(row[3])
    ]


def quiet_parties(
    connection: sqlite3.Connection,
    *,
    today: date,
    min_days: int = 60,
    with_stock_only: bool = False,
    tag: str | None = None,
) -> list[QuietParty]:
    """Active parties with nothing recorded for at least ``min_days``, quietest first.

    A party that has never had a movement counts as quiet since the day it was created, so a
    record keyed once and never used does not hide in the customer list.
    """
    sql = _READ
    parameters: dict[str, object] = {}
    if tag is not None and tag.strip():
        sql = sql.replace(
            "WHERE p.active = 1",
            "WHERE p.active = 1 AND p.id IN (SELECT party_id FROM party_tags WHERE tag = :tag)",
        )
        parameters["tag"] = " ".join(tag.split()).lower()
    rows = connection.execute(sql, parameters).fetchall()
    out: list[QuietParty] = []
    for row in rows:
        stamps = [
            parse_iso_date(str(value)[:10], field="last_seen")
            for value in (row[4], row[5])
            if value is not None
        ]
        last_seen = max(stamps) if stamps else None
        if last_seen is None:
            created = connection.execute(
                "SELECT created_at FROM parties WHERE code = ?", (str(row[0]),)
            ).fetchone()
            last_seen = (
                None
                if created is None or created[0] is None
                else parse_iso_date(str(created[0])[:10], field="created_at")
            )
        days_quiet = NEVER_SEEN if last_seen is None else (today - last_seen).days
        if days_quiet < min_days:
            continue
        # The holdings are the deposit-bearing quantity for both tracking models, so the
        # pooled row is not added on top: it would count the same crates twice.
        containers_out = int(row[6])
        cash = int(row[8])
        if with_stock_only and not (containers_out or cash):
            continue
        out.append(
            QuietParty(
                party_code=str(row[0]),
                party_name=str(row[1]),
                last_seen=last_seen,
                days_quiet=days_quiet,
                containers_out=containers_out,
                cash_cents=cash,
                phone=None if row[2] is None else str(row[2]),
                email=None if row[3] is None else str(row[3]),
            )
        )
    out.sort(key=lambda item: (-item.containers_out, -item.days_quiet, item.party_code))
    return out
