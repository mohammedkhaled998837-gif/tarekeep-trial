"""What the book owed at each month end, split by container type.

The total says whether the depot is owed more than it was. The split says why: a book that
grew because one type went out on hire is a different business from one that grew because
another type stopped coming back, and the two lead to different prices next quarter.

Each month end is read with the same function that answers "what did we owe on the
thirtieth", so a return entered in April does not change what March said.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.months import recent_months


@dataclass(frozen=True)
class DepositMonth:
    """One type at one month end: how many were out, and what they were worth."""

    month: str
    type_code: str
    quantity: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "type": self.type_code,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
        }


def deposit_months(
    connection: sqlite3.Connection, *, until: date, months: int
) -> tuple[DepositMonth, ...]:
    """Each of the last ``months`` month ends, newest first, split by type."""
    codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT id, code FROM container_types").fetchall()
    }
    found: list[DepositMonth] = []
    for label, _start, end in recent_months(until, months=months):
        per_type: dict[str, tuple[int, int]] = {}
        for (_party_id, type_id), (quantity, value) in liability_as_of(connection, on=end).items():
            held, worth = per_type.get(type_id, (0, 0))
            per_type[type_id] = (held + quantity, worth + value)
        for type_id, (quantity, value) in sorted(
            per_type.items(), key=lambda item: (-item[1][1], codes.get(item[0], item[0]))
        ):
            found.append(
                DepositMonth(
                    month=label,
                    type_code=codes.get(type_id, type_id),
                    quantity=quantity,
                    value_cents=value,
                )
            )
    return tuple(found)
