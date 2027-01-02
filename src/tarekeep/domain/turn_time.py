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
from tarekeep.domain.movement_records import came_back, live_movement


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
    """Average and worst turnaround per type, for what came back in the period.

    A lot is back on the day of its last return, whichever was entered last. A docket that
    was cancelled or replaced never stayed with anybody, so its lot is no turnaround.
    """
    rows = connection.execute(
        f"""
        SELECT * FROM (
            SELECT t.code, t.name, h.issued_on,
                   MAX(CASE WHEN {came_back("m", ":until")}
                            OR (m.kind != 'return' AND {live_movement("m", ":until")})
                       THEN m.occurred_on END) AS back_on,
                   h.quantity_issued - COALESCE(SUM(
                       CASE WHEN m.id IS NULL THEN 0 ELSE hc.quantity END), 0) AS still_out
            FROM deposit_holdings AS h
            JOIN container_types AS t ON t.id = h.type_id
            LEFT JOIN holding_consumptions AS hc ON hc.holding_id = h.id
            LEFT JOIN movements AS m ON m.id = hc.movement_id AND m.occurred_on <= :until
            WHERE h.acquired_on <= :until
            GROUP BY h.id
        ) WHERE still_out > 0 OR back_on >= :since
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
        if not row[4]:
            closed = parse_iso_date(str(row[3])[:10], field="back_on")
            returned.setdefault(code, []).append((closed - issued).days)
        else:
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
