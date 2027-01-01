"""How much of what a customer takes actually comes back.

Deposit money hides a slow leak: a customer who takes a hundred crates a month and brings back
ninety is not a customer who returns nothing, they are a customer whose stock is quietly becoming
theirs. This reads the returns against the issues per customer, so the ones who keep what they take
come up before the deposit is written off.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.return_rates import per_hundred, return_totals


@dataclass(frozen=True)
class ReturnRate:
    """One customer's returns measured against what they were issued."""

    party_code: str
    party_name: str
    issued: int
    returned: int

    @property
    def rate(self) -> float:
        """Containers back for every hundred issued."""
        return per_hundred(self.issued, self.returned)

    @property
    def kept(self) -> int:
        """Containers issued and not yet back."""
        return self.issued - self.returned

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "issued": self.issued,
            "returned": self.returned,
            "kept": self.kept,
            "rate": round(self.rate, 1),
        }


def party_return_rates(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[ReturnRate, ...]:
    """Every customer issued stock in the period, the weakest return rate first."""
    totals = return_totals(connection, since=since, until=until, by="party")
    return tuple(ReturnRate(*row) for row in totals)
