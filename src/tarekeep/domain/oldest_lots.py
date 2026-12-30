"""The deposit lots that have been out with customers the longest.

Deposit is owed on what is still out, and a lot that has been out for a year is a
different risk from one that went out last week: the customer may have forgotten it,
and the depot's own records are the only thing still holding the claim. This reads the
open lots oldest first, with what each one is still worth at the rate it was charged.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import outstanding_as_of


@dataclass(frozen=True)
class OpenLot:
    """One deposit lot still out with a customer."""

    party_code: str
    party_name: str
    type_code: str
    issued_on: date
    quantity_outstanding: int
    rate_cents: int

    @property
    def value_cents(self) -> int:
        """What the lot still carries at the rate it was charged."""
        return self.rate_cents * self.quantity_outstanding

    def age_days(self, on: date) -> int:
        """How long the lot has been out."""
        return (on - self.issued_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "type": self.type_code,
            "issued_on": self.issued_on.isoformat(),
            "days": self.age_days(on),
            "quantity": self.quantity_outstanding,
            "rate_cents": self.rate_cents,
            "value_cents": self.value_cents,
        }


def oldest_lots(
    connection: sqlite3.Connection, *, on: date, over_days: int | None = None
) -> tuple[OpenLot, ...]:
    """The lots still out on the day, the oldest first, optionally only the ones out a while.

    The lots are read as they stood on that day, not as they stand now: a return entered in
    December for a November docket leaves November's outstanding untouched, so a report about
    a past day has to read the past.
    """
    parties = {
        str(row[0]): (str(row[1]), str(row[2]))
        for row in connection.execute("SELECT id, code, name FROM parties").fetchall()
    }
    types = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT id, code FROM container_types").fetchall()
    }
    lots = tuple(
        sorted(
            (
                OpenLot(
                    party_code=parties.get(lot.party_id, ("", ""))[0],
                    party_name=parties.get(lot.party_id, ("", ""))[1],
                    type_code=types.get(lot.type_id, ""),
                    issued_on=lot.issued_on,
                    quantity_outstanding=lot.quantity_outstanding,
                    rate_cents=lot.rate_cents,
                )
                for lot in outstanding_as_of(connection, on=on)
            ),
            key=lambda lot: (lot.issued_on, lot.party_code, lot.type_code),
        )
    )
    if over_days is None:
        return lots
    return tuple(lot for lot in lots if lot.age_days(on) >= over_days)
