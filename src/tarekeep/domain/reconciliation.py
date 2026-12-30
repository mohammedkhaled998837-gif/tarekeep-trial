"""Reconciling the two halves of a deposit: the cash and the stock.

The holdings say what the operator owes back. The settlements say what money
actually moved. Nothing in the tool compared the two firm-wide, so the number a
month-end starts from was only visible one party at a time. This report puts them
side by side: what is held, what is owed, and the difference that somebody has to
explain.

A positive difference is cash the operator is sitting on beyond the deposit it
owes - usually a deposit taken before the stock was issued, or a return whose
refund has not been handed back. A negative one is deposit owed with no cash
behind it - usually stock issued on account. Both are ordinary; what matters is
that nobody has to add the columns up by hand to see them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import exposure_cents, liability_as_of
from tarekeep.domain.parties import list_parties, require_party
from tarekeep.domain.settlement_queries import cash_held_as_of
from tarekeep.domain.settlements import cash_held


@dataclass(frozen=True)
class ReconciliationRow:
    """One party's two halves, and the gap between them."""

    party_code: str
    party_name: str
    held_cents: int
    owed_cents: int

    @property
    def difference_cents(self) -> int:
        """Cash held less deposit owed: what a month-end has to explain."""
        return self.held_cents - self.owed_cents

    @property
    def balanced(self) -> bool:
        return self.difference_cents == 0


@dataclass(frozen=True)
class Reconciliation:
    """Every party that has cash or stock, and the firm-wide gap."""

    rows: tuple[ReconciliationRow, ...]

    @property
    def held_cents(self) -> int:
        return sum(row.held_cents for row in self.rows)

    @property
    def owed_cents(self) -> int:
        return sum(row.owed_cents for row in self.rows)

    @property
    def difference_cents(self) -> int:
        return self.held_cents - self.owed_cents

    @property
    def balanced(self) -> bool:
        return self.difference_cents == 0

    @property
    def parties_out(self) -> int:
        """How many parties have cash and stock that do not agree."""
        return sum(1 for row in self.rows if not row.balanced)


def reconcile(
    connection: sqlite3.Connection,
    *,
    only_differences: bool = False,
    refunds_due: bool = False,
    party_reference: str | None = None,
    tag: str | None = None,
    on: date | None = None,
    min_difference_cents: int | None = None,
) -> Reconciliation:
    """Cash held against deposit owed, for every party that has either.

    Both numbers come from the module that owns them - the settlement position and
    the holding exposure - so this report cannot disagree with ``parties
    settlements`` or ``reports exposure`` about a party they both describe.

    ``min_difference_cents`` keeps only the parties whose two halves disagree by at
    least that much, either way: the rounding dust is left out so the material gaps
    are the ones on the page.

    ``refunds_due`` narrows the list to the parties holding cash with no stock left:
    money the operator is sitting on and can hand back today, which is the list a
    counter works through when a customer comes in to settle up.
    """
    parties = (
        [require_party(connection, party_reference)]
        if party_reference is not None
        else list_parties(connection, tag=tag)
    )
    rows: list[ReconciliationRow] = []
    owed_by_party: dict[str, int] = {}
    if on is not None:
        for (held_party, _), (_, value) in liability_as_of(connection, on=on).items():
            owed_by_party[held_party] = owed_by_party.get(held_party, 0) + value
    for party in parties:
        if on is None:
            held = cash_held(connection, party_id=party.id)
            owed = exposure_cents(connection, party_id=party.id)
        else:
            # Both halves cut off at the same day, for the reason the month-end reports
            # read a day: cash collected in December against stock out in November is a
            # difference nobody can explain.
            held = cash_held_as_of(connection, on=on, party_id=party.id)
            owed = owed_by_party.get(party.id, 0)
        if held == 0 and owed == 0 and party_reference is None:
            continue
        row = ReconciliationRow(
            party_code=party.code,
            party_name=party.name,
            held_cents=held,
            owed_cents=owed,
        )
        if only_differences and row.balanced:
            continue
        if refunds_due and not (row.held_cents > 0 and row.owed_cents == 0):
            continue
        rows.append(row)
    rows.sort(key=lambda row: (-abs(row.difference_cents), row.party_code))
    if min_difference_cents is not None:
        rows = [row for row in rows if abs(row.difference_cents) >= min_difference_cents]
    return Reconciliation(rows=tuple(rows))
