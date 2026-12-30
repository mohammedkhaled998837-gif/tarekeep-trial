"""The two shapes a deposit lot is read and written as.

Both the read side (:mod:`tarekeep.domain.holding_queries`) and the write side
(:mod:`tarekeep.domain.holdings`) hand these around, so they live on their own and
neither module has to import the other.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class Holding:
    """One open deposit lot."""

    id: str
    party_id: str
    type_id: str
    issue_movement_id: str
    rate_cents: int
    quantity_issued: int
    quantity_outstanding: int
    issued_on: date
    acquired_on: date
    closed_on: date | None

    def value_cents(self) -> int:
        """What this lot is still worth to the customer."""
        return self.quantity_outstanding * self.rate_cents

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "party_id": self.party_id,
            "type_id": self.type_id,
            "issue_movement_id": self.issue_movement_id,
            "rate_cents": self.rate_cents,
            "quantity_issued": self.quantity_issued,
            "quantity_outstanding": self.quantity_outstanding,
            "issued_on": to_iso_date(self.issued_on),
            "acquired_on": to_iso_date(self.acquired_on),
            "closed_on": None if self.closed_on is None else to_iso_date(self.closed_on),
        }


@dataclass(frozen=True)
class Consumption:
    """How much of one holding a movement took."""

    holding_id: str
    quantity: int
    rate_cents: int
    issued_on: date

    def value_cents(self) -> int:
        """What the consumed quantity was worth at its held rate."""
        return self.quantity * self.rate_cents
