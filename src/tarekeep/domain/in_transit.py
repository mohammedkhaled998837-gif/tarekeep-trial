"""What is on the road, with which carrier, and what it carries.

A container handed to a carrier leaves the site and has not reached the customer: it
sits in a state nothing on the shelf shows. The deposit on it is charged to the
customer already, so the money is on the book while the crate is in a van. This reads
those serials back, how long each has been moving, and what its deposit comes to, so a
van that never arrived is a line rather than a phone call three weeks later.

Only serial-tracked containers can be in transit: a pooled type is a balance at a
place, and a balance cannot be on a road.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.rate_lookup import list_rates, rate_on
from tarekeep.spec.enums import ContainerState


@dataclass(frozen=True)
class InTransitContainer:
    """One serial container in a carrier's hands."""

    serial: str
    type_code: str
    carrier_code: str
    carrier_name: str
    from_code: str
    since: date
    days: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "serial": self.serial,
            "type": self.type_code,
            "carrier": self.carrier_code,
            "name": self.carrier_name,
            "from_party": self.from_code,
            "since": self.since.isoformat(),
            "days": self.days,
            "value_cents": self.value_cents,
        }


def in_transit(
    connection: sqlite3.Connection,
    *,
    as_of: date,
    carrier_id: str | None = None,
    from_party_id: str | None = None,
) -> tuple[InTransitContainer, ...]:
    """Serials with a carrier on the day, the longest on the road first.

    The customer the stock came from is on every row: a carrier's load is somebody's
    deposit, and "whose crates are on that van" is the question the yard asks first.
    """
    rows = connection.execute(
        """
        SELECT c.serial, t.code, t.id, p.code, p.name, m.occurred_on,
               COALESCE(source.code, '-') AS from_code
        FROM containers AS c
        JOIN container_types AS t ON t.id = c.type_id
        JOIN parties AS p ON p.id = c.holder_party_id
        JOIN movement_containers AS mc ON mc.container_id = c.id
        JOIN movements AS m ON m.id = mc.movement_id
        LEFT JOIN parties AS source ON source.id = m.from_party_id
        WHERE c.state = :state
          AND m.kind = 'transfer'
          AND m.occurred_on <= :as_of
          AND (:carrier_id IS NULL OR c.holder_party_id = :carrier_id)
          AND (:from_party_id IS NULL OR m.from_party_id = :from_party_id)
          AND m.occurred_on = (
              SELECT MAX(m2.occurred_on)
              FROM movement_containers AS mc2
              JOIN movements AS m2 ON m2.id = mc2.movement_id
              WHERE mc2.container_id = c.id AND m2.kind = 'transfer'
          )
        ORDER BY m.occurred_on, c.serial
        """,
        {
            "state": ContainerState.IN_TRANSIT.value,
            "as_of": to_iso_date(as_of),
            "carrier_id": carrier_id,
            "from_party_id": from_party_id,
        },
    ).fetchall()
    rates = list_rates(connection)
    found: list[InTransitContainer] = []
    for row in rows:
        since = date.fromisoformat(str(row[5]))
        rate = rate_on(rates.get(str(row[2])), since)
        found.append(
            InTransitContainer(
                serial=str(row[0]),
                type_code=str(row[1]),
                carrier_code=str(row[3]),
                carrier_name=str(row[4]),
                from_code=str(row[6]),
                since=since,
                days=(as_of - since).days,
                value_cents=rate,
            )
        )
    return tuple(found)


def carrier_totals(
    rows: tuple[InTransitContainer, ...],
) -> tuple[tuple[str, str, int, int], ...]:
    """What each carrier is holding, the carrier with the most stock first."""
    totals: dict[tuple[str, str], tuple[int, int]] = {}
    for row in rows:
        count, value = totals.get((row.carrier_code, row.carrier_name), (0, 0))
        totals[(row.carrier_code, row.carrier_name)] = (count + 1, value + row.value_cents)
    return tuple(
        sorted(
            ((code, name, count, value) for (code, name), (count, value) in totals.items()),
            key=lambda item: (-item[2], item[0]),
        )
    )
