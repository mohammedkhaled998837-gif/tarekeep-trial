"""Promises made against the stock that can actually keep them.

A depot can promise the same forty crates to three customers because nothing stops it: a
reservation holds no stock. What it holds is the operator's word. This reads the promises
still open per type against what is on site, so a promise the yard cannot keep is seen before
the customer arrives with a lorry.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class PromiseLoad:
    """One type's open promises against the stock standing on site."""

    type_code: str
    type_name: str
    promised: int
    on_site: int
    out_with_parties: int

    @property
    def short_cents(self) -> int:
        """How many promised containers the yard cannot supply today."""
        return max(0, self.promised - self.on_site)

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "promised": self.promised,
            "on_site": self.on_site,
            "out_with_parties": self.out_with_parties,
            "short": self.short_cents,
        }


def promise_loads(connection: sqlite3.Connection) -> list[PromiseLoad]:
    """Every active type with a promise or stock, the ones short first."""
    rows = connection.execute(
        """
        SELECT t.code, t.name,
               (SELECT COALESCE(SUM(r.quantity), 0) FROM reservations AS r
                 WHERE r.type_id = t.id AND r.status = 'open'),
               (SELECT COUNT(*) FROM containers AS c
                 WHERE c.type_id = t.id AND c.state = 'available' AND c.retired_on IS NULL)
             + (SELECT COALESCE(SUM(b.quantity), 0) FROM pool_balances AS b
                 WHERE b.type_id = t.id AND b.party_id IS NULL),
               (SELECT COALESCE(SUM(h.quantity_outstanding), 0) FROM deposit_holdings AS h
                 WHERE h.type_id = t.id)
        FROM container_types AS t
        WHERE t.active = 1
        ORDER BY t.code
        """
    ).fetchall()
    out = [
        PromiseLoad(
            type_code=str(row[0]),
            type_name=str(row[1]),
            promised=int(row[2]),
            on_site=int(row[3]),
            out_with_parties=int(row[4]),
        )
        for row in rows
    ]
    out = [item for item in out if item.promised or item.on_site]
    out.sort(key=lambda item: (-item.short_cents, -item.promised, item.type_code))
    return out
