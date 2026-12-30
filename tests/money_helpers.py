"""The two lookups the money interaction tests share: a party id and a statement."""

from __future__ import annotations

from datetime import date

from tarekeep.clock import FixedClock
from tarekeep.domain import statements
from tarekeep.spec.models import Actor, Statement
from tarekeep.store import Database


def party_id(depot: Database, code: str) -> str:
    row = depot.connection.execute("SELECT id FROM parties WHERE code = ?", (code,)).fetchone()
    return str(row["id"])


def statement(
    depot: Database, clock: FixedClock, actor: Actor, *, party: str, start: date, end: date
) -> Statement:
    with depot.transaction() as connection:
        return statements.generate(
            connection,
            clock,
            actor=actor,
            party_reference=party,
            period_start=start,
            period_end=end,
        )
