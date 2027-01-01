"""How long the stock that came back had been out, month by month.

Turn time says how long a type is out on average. Read month by month over the returns that
actually came in, it says whether the yard is getting its stock back faster or slower than it
used to, which is a different question from how much is still out.

The average is weighted by containers, not by movements: one return of forty crates is forty
answers to "how long was this out", and a month with one big return is not one answer.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement


@dataclass(frozen=True)
class ReturnLagMonth:
    """One month of returns, with the average days each container had been out."""

    month: str
    returns: int
    quantity: int
    average_days: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "returns": self.returns,
            "quantity": self.quantity,
            "average_days": self.average_days,
        }


def return_lag_months(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[ReturnLagMonth, ...]:
    """Returns by the month they landed, newest first, with the wait each lot carried."""
    rows = connection.execute(
        f"""
        SELECT substr(m.occurred_on, 1, 7) AS month,
               COUNT(DISTINCT m.id) AS returns,
               COALESCE(SUM(hc.quantity), 0) AS quantity,
               COALESCE(SUM(
                   (julianday(m.occurred_on) - julianday(h.issued_on)) * hc.quantity
               ), 0) AS container_days
        FROM movements AS m
        JOIN holding_consumptions AS hc ON hc.movement_id = m.id
        JOIN deposit_holdings AS h ON h.id = hc.holding_id
        WHERE m.kind = 'return' AND {live_movement("m", ":until")}
          AND m.occurred_on >= :since
          AND m.occurred_on <= :until
        GROUP BY month
        ORDER BY month DESC
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    found: list[ReturnLagMonth] = []
    for row in rows:
        quantity = int(row["quantity"])
        container_days = float(row["container_days"])
        found.append(
            ReturnLagMonth(
                month=str(row["month"]),
                returns=int(row["returns"]),
                quantity=quantity,
                average_days=0 if quantity == 0 else round(container_days / quantity),
            )
        )
    return tuple(found)
