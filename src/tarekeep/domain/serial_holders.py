"""Which customers are holding the serial-tracked containers.

A serial-tracked type is the expensive stock, and a customer holding six drums is a different
risk from one holding six pooled crates: the drums have numbers the yard knows. This reads the
serials out with each customer, by type.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class SerialHolder:
    """One customer's serial-tracked holdings."""

    party_code: str
    party_name: str
    type_code: str
    serials: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "type": self.type_code,
            "serials": self.serials,
            "value_cents": self.value_cents,
        }


def serial_holders(connection: sqlite3.Connection) -> tuple[SerialHolder, ...]:
    """Every customer holding serials, the most serials first.

    The value beside the count is what the open lots for that party and type carry: the
    serials say what is out, the lots say what it is worth, and the two are read together
    because a serial the yard cannot find is still a deposit somebody owes. A serial written
    off as lost keeps the name of its last holder, and it is not out with anybody.
    """
    rows = connection.execute(
        """
        SELECT p.code, p.name, t.code, COUNT(*),
               COALESCE((
                   SELECT SUM(h.quantity_outstanding * h.rate_cents)
                   FROM deposit_holdings AS h
                   WHERE h.party_id = p.id AND h.type_id = t.id
               ), 0) AS value_cents
        FROM containers AS c
        JOIN parties AS p ON p.id = c.holder_party_id
        JOIN container_types AS t ON t.id = c.type_id
        WHERE c.state IN ('issued', 'in_transit') AND c.holder_party_id IS NOT NULL
        GROUP BY p.id, t.id
        ORDER BY COUNT(*) DESC, p.code, t.code
        """
    ).fetchall()
    return tuple(
        SerialHolder(
            party_code=str(row[0]),
            party_name=str(row[1]),
            type_code=str(row[2]),
            serials=int(row[3]),
            value_cents=int(row[4]),
        )
        for row in rows
    )
