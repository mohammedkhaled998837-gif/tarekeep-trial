"""How long a container actually stays out with a customer.

A deposit is not income: the crate comes back and the money goes out. The number that decides
whether a type is worth carrying is how long it is gone, because a crate that comes back in
three days earns its deposit ten times over and one that comes back after a season does not.
This reads every closed holding in a period and the ones still open, by type.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date


@dataclass(frozen=True)
class TurnTime:
    """One container type's turnaround over a period."""

    type_code: str
    type_name: str
    returned: int
    average_days: float
    longest_days: int
    still_out: int
    oldest_days: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "returned": self.returned,
            "average_days": round(self.average_days, 2),
            "longest_days": self.longest_days,
            "still_out": self.still_out,
            "oldest_days": self.oldest_days,
        }


def turn_times(connection: sqlite3.Connection, *, since: date, until: date) -> list[TurnTime]:
    """Average and worst turnaround per type, for what came back in the period."""
    rows = connection.execute(
        """
        SELECT t.code, t.name, h.issued_on, h.closed_on, h.quantity_outstanding
        FROM deposit_holdings AS h
        JOIN container_types AS t ON t.id = h.type_id
        WHERE (h.closed_on IS NOT NULL AND h.closed_on >= :since AND h.closed_on <= :until)
           OR h.quantity_outstanding > 0
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    names: dict[str, str] = {}
    returned: dict[str, list[int]] = {}
    still_out: dict[str, list[int]] = {}
    for row in rows:
        code = str(row[0])
        names[code] = str(row[1])
        issued = parse_iso_date(str(row[2])[:10], field="issued_on")
        if row[3] is not None:
            closed = parse_iso_date(str(row[3])[:10], field="closed_on")
            returned.setdefault(code, []).append((closed - issued).days)
        elif int(row[4]) > 0:
            still_out.setdefault(code, []).append((until - issued).days)
    out: list[TurnTime] = []
    for code in sorted(set(returned) | set(still_out)):
        back = returned.get(code, [])
        out_now = still_out.get(code, [])
        out.append(
            TurnTime(
                type_code=code,
                type_name=names[code],
                returned=len(back),
                average_days=sum(back) / len(back) if back else 0.0,
                longest_days=max(back) if back else 0,
                still_out=len(out_now),
                oldest_days=max(out_now) if out_now else 0,
            )
        )
    out.sort(key=lambda item: (-item.average_days, item.type_code))
    return out
