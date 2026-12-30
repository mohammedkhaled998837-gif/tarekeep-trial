"""The covering note that goes out with a run of demands.

The demand letters go out one envelope at a time, and the office that sends them has no page that
says what the run came to. This writes the covering note for a run: every customer with deposit
still owed, what each one carries and the total the run asks for, so the post bag is counted before
it leaves rather than after somebody queries it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.money import format_cents


@dataclass(frozen=True)
class RunLine:
    """One customer in the run and what their demand asks for."""

    party_code: str
    party_name: str
    containers: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "containers": self.containers,
            "value_cents": self.value_cents,
        }


def demand_run(connection: sqlite3.Connection, *, on: date) -> tuple[str, tuple[RunLine, ...]]:
    """The covering note for a run of demands, and the customers it lists.

    The run is read on its own day: what each customer held then, at the rate it carried then.
    A customer who gave the stock back after the run went out would otherwise drop off it, and
    the note would say fewer letters went out than did.
    """
    parties = {
        str(row[0]): (str(row[1]), str(row[2]))
        for row in connection.execute("SELECT p.id, p.code, p.name FROM parties AS p").fetchall()
    }
    held: dict[str, list[int]] = {}
    for holding in outstanding_as_of(connection, on=on):
        bucket = held.setdefault(holding.party_id, [0, 0])
        bucket[0] += holding.quantity_outstanding
        bucket[1] += holding.quantity_outstanding * holding.rate_cents
    lines = tuple(
        RunLine(
            party_code=parties[party_id][0],
            party_name=parties[party_id][1],
            containers=bucket[0],
            value_cents=bucket[1],
        )
        for party_id, bucket in sorted(
            held.items(), key=lambda item: (-item[1][1], parties[item[0]][0])
        )
    )
    total = sum(item.value_cents for item in lines)
    body: list[str] = [
        heading_line("Demands going out"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Letters", str(len(lines))),
                ("Containers", str(sum(item.containers for item in lines))),
                ("Deposit asked for", format_cents(total)),
            ]
        ),
        paragraph(
            "Every customer below is holding stock we have charged deposit against. "
            "Each one has their own letter in this run; this page is the run itself."
        ),
    ]
    if lines:
        body.extend(
            rows_table(
                ("PARTY", "NAME", "CONTAINERS", "DEPOSIT"),
                [
                    (
                        item.party_code,
                        item.party_name,
                        str(item.containers),
                        format_cents(item.value_cents),
                    )
                    for item in lines
                ],
            )
        )
    else:
        body.append(paragraph("Nobody is holding stock today, so there is nothing to demand."))
    return page(title="Demands going out", heading="Demands going out", lines=body), lines
