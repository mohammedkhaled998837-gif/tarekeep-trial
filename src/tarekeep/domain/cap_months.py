"""How many customers sat past their cap, and by how much, at each month end.

A cap is checked when stock goes out, so a customer drifts past it without a single issue being
refused: a rate rise, a transfer, or a correction does it. The over-cap report names them today.
Read at each month end, the same reading says whether the drift is being caught: a book where
the number past the cap keeps rising is a book whose caps are decoration.

Each month end is read by the same function the today report uses, so the two cannot disagree
about who was over.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.months import recent_months
from tarekeep.domain.over_cap import over_cap


@dataclass(frozen=True)
class CapMonth:
    """One month end: how many were past their cap, and by how much in total."""

    month: str
    parties: int
    over_cents: int
    worst_code: str | None
    worst_over_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "parties": self.parties,
            "over_cents": self.over_cents,
            "worst": self.worst_code,
            "worst_over_cents": self.worst_over_cents,
        }


def cap_months(connection: sqlite3.Connection, *, until: date, months: int) -> tuple[CapMonth, ...]:
    """Each of the last ``months`` month ends, newest first, with who was past their cap."""
    found: list[CapMonth] = []
    for label, _start, end in recent_months(until, months=months):
        readings = over_cap(connection, on=end)
        worst = max(readings, key=lambda item: item.over_cents) if readings else None
        found.append(
            CapMonth(
                month=label,
                parties=len(readings),
                over_cents=sum(item.over_cents for item in readings),
                worst_code=None if worst is None else worst.party_code,
                worst_over_cents=0 if worst is None else worst.over_cents,
            )
        )
    return tuple(found)
