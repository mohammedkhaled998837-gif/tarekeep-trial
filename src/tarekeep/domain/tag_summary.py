"""The depot read one label at a time.

Labels exist so a group of customers can be looked at together, but until now they only
narrowed other reports. This answers the group's own question: how many customers carry the
label, what they hold, what cash they have on the books, and what their stock is worth today,
so "how is wholesale doing" is one page.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.settlement_queries import cash_held_as_of


@dataclass(frozen=True)
class TagSummary:
    """One label's customers and what they carry between them."""

    tag: str
    parties: int
    containers_out: int
    value_cents: int
    cash_cents: int

    @property
    def gap_cents(self) -> int:
        """Cash held less deposit owed for the group."""
        return self.cash_cents - self.value_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "tag": self.tag,
            "parties": self.parties,
            "containers_out": self.containers_out,
            "value_cents": self.value_cents,
            "cash_cents": self.cash_cents,
            "gap_cents": self.gap_cents,
        }


def tag_summaries(connection: sqlite3.Connection, *, on: date) -> list[TagSummary]:
    """Every label in use, read with what its customers carry."""
    labels = [
        str(row[0])
        for row in connection.execute("SELECT DISTINCT tag FROM party_tags ORDER BY tag").fetchall()
    ]
    return [tag_summary(connection, tag=label, on=on) for label in labels]


def tag_summary(connection: sqlite3.Connection, *, tag: str, on: date) -> TagSummary:
    """One label, read with what its customers carry today."""
    cleaned = " ".join(tag.split()).lower()
    parties = [
        str(row[0])
        for row in connection.execute(
            "SELECT party_id FROM party_tags WHERE tag = ? ORDER BY party_id", (cleaned,)
        ).fetchall()
    ]
    wanted = set(parties)
    containers = 0
    value = 0
    for (party_id, _type_id), (quantity, held_value) in liability_as_of(connection, on=on).items():
        if party_id in wanted:
            containers += quantity
            value += held_value
    cash = 0
    for party_id in parties:
        cash += cash_held_as_of(connection, on=on, party_id=party_id)
    return TagSummary(
        tag=cleaned,
        parties=len(parties),
        containers_out=containers,
        value_cents=value,
        cash_cents=cash,
    )
