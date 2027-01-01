"""How much of each type comes back after it goes out.

Damage is measured per type already; returns are not, and they are the other half of the same
question. A type that goes out a thousand times and comes back eight hundred is either being kept
or being lost, and either way the pool pays for it, so this reads the returns against the issues per
type for a period.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.return_rates import per_hundred, return_totals


@dataclass(frozen=True)
class TypeReturnRate:
    """One type's returns measured against what went out."""

    type_code: str
    type_name: str
    issued: int
    returned: int

    @property
    def rate(self) -> float:
        """Containers back for every hundred issued."""
        return per_hundred(self.issued, self.returned)

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "issued": self.issued,
            "returned": self.returned,
            "rate": round(self.rate, 1),
        }


def type_return_rates(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[TypeReturnRate, ...]:
    """Every type issued in the period, the weakest return rate first."""
    totals = return_totals(connection, since=since, until=until, by="type")
    return tuple(TypeReturnRate(*row) for row in totals)
