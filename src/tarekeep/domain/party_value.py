"""What each customer has been worth to the depot.

The customer list says who exists. The exposure report says what they owe today. Neither
says who has actually been worth keeping: how many containers passed through their hands,
how much deposit money came in over the whole relationship, and how long they have been
trading. This reads that per customer, biggest first.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.movement_records import live_movement


@dataclass(frozen=True)
class PartyValue:
    """One customer's whole record in numbers."""

    party_code: str
    party_name: str
    first_seen: date | None
    movements: int
    containers_handled: int
    collected_cents: int
    refunded_cents: int
    statements: int

    @property
    def net_cents(self) -> int:
        """Deposit money taken less deposit money handed back, over the relationship."""
        return self.collected_cents - self.refunded_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "first_seen": None if self.first_seen is None else to_iso_date(self.first_seen),
            "movements": self.movements,
            "containers_handled": self.containers_handled,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "net_cents": self.net_cents,
            "statements": self.statements,
        }


def party_values(
    connection: sqlite3.Connection, *, limit: int = 20, min_movements: int = 1
) -> list[PartyValue]:
    """Every trading customer read as a whole, the busiest first."""
    rows = connection.execute(
        f"""
        SELECT p.code, p.name,
               (SELECT MIN(m.occurred_on) FROM movements AS m
                 WHERE (m.from_party_id = p.id OR m.to_party_id = p.id)
                   AND {live_movement("m")}) AS first_moved,
               (SELECT COUNT(*) FROM movements AS m
                 WHERE (m.from_party_id = p.id OR m.to_party_id = p.id)
                   AND {live_movement("m")}) AS movements,
               (SELECT COALESCE(SUM(m.quantity), 0) FROM movements AS m
                 WHERE (m.from_party_id = p.id OR m.to_party_id = p.id)
                   AND {live_movement("m")}) AS containers,
               (SELECT COALESCE(SUM(CASE WHEN s.kind = 'collected'
                                         THEN s.amount_cents ELSE 0 END), 0)
                  FROM settlements AS s WHERE s.party_id = p.id) AS collected,
               (SELECT COALESCE(SUM(CASE WHEN s.kind = 'refunded'
                                         THEN s.amount_cents ELSE 0 END), 0)
                  FROM settlements AS s WHERE s.party_id = p.id) AS refunded,
               (SELECT COUNT(*) FROM statements AS st WHERE st.party_id = p.id) AS statements
        FROM parties AS p
        WHERE p.active = 1
        ORDER BY p.code
        """
    ).fetchall()
    out: list[PartyValue] = []
    for row in rows:
        movements = int(row[3])
        if movements < min_movements:
            continue
        out.append(
            PartyValue(
                party_code=str(row[0]),
                party_name=str(row[1]),
                first_seen=(
                    None
                    if row[2] is None
                    else parse_iso_date(str(row[2])[:10], field="first_moved")
                ),
                movements=movements,
                containers_handled=int(row[4]),
                collected_cents=int(row[5]),
                refunded_cents=int(row[6]),
                statements=int(row[7]),
            )
        )
    out.sort(key=lambda item: (-item.containers_handled, -item.collected_cents, item.party_code))
    return out[:limit] if limit > 0 else out
