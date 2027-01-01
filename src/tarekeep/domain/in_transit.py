"""What is on the road, with which carrier, and what it carries.

A container handed to a carrier leaves the site and has not reached the customer: it
sits in a state nothing on the shelf shows. The carrier takes over the
sender's lots at their original rates. This reads
those serials back, how long each has been moving, and what its deposit comes to, so a
van that never arrived is a line rather than a phone call three weeks later.

Only serial-tracked containers can be in transit: a pooled type is a balance at a
place, and a balance cannot be on a road.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import SERIAL_STATES, outstanding_as_of
from tarekeep.errors import RuleViolation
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
        f"""
        SELECT c.serial, t.code, t.id, p.code, p.name, m.occurred_on,
               COALESCE(source.code, '-') AS from_code,p.id,m.id,m.from_party_id
        FROM ({SERIAL_STATES}) AS c
        JOIN container_types AS t ON t.id = c.type_id
        JOIN parties AS p ON p.id = c.holder_party_id
        JOIN movements AS m ON m.id = c.movement_id
        LEFT JOIN parties AS source ON source.id = m.from_party_id
        WHERE c.state = :state
          AND m.kind = 'transfer'
          AND m.occurred_on <= :as_of
          AND (:carrier_id IS NULL OR c.holder_party_id = :carrier_id)
        ORDER BY m.occurred_on, c.serial
        """,
        {
            "state": ContainerState.IN_TRANSIT.value,
            "as_of": to_iso_date(as_of),
            "carrier_id": carrier_id,
        },
    ).fetchall()
    values = _serial_values(connection, rows, as_of)
    found: list[InTransitContainer] = []
    for row in rows:
        if from_party_id is not None and row[9] != from_party_id:
            continue
        since = date.fromisoformat(str(row[5]))
        rate = values[row[0]]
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


def _serial_values(
    connection: sqlite3.Connection, rows: list[sqlite3.Row], on: date
) -> dict[str, int]:
    """Match each serial to outstanding lots from its transfer before applying a sender filter.

    Ledger lots are consumed FIFO even when a different serial is returned. In that case
    allocate the remaining lots of the same carrier and type to the unmatched serials.
    """
    groups = {(row[7], row[2]) for row in rows}
    prices: dict[tuple[str, str, str], deque[int]] = defaultdict(deque)
    for lot in outstanding_as_of(connection, on=on):
        if (lot.party_id, lot.type_id) in groups:
            prices[lot.party_id, lot.type_id, lot.issue_movement_id].extend(
                [lot.rate_cents] * lot.quantity_outstanding
            )
    values = {}
    for row in rows:
        available = prices[row[7], row[2], row[8]]
        if available:
            values[row[0]] = available.popleft()
    spare: dict[tuple[str, str], deque[int]] = defaultdict(deque)
    for (party, typ, _), rates in prices.items():
        spare[party, typ].extend(rates)
    for row in rows:
        if row[0] not in values:
            rates = spare[row[7], row[2]]
            if not rates:
                raise RuleViolation(
                    f"no deposit lot for {row[0]}. Run db verify", code="transit.missing_lot"
                )
            values[row[0]] = rates.popleft()
    return values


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
