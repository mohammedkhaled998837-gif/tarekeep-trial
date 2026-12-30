"""The page that answers a customer's dispute in writing.

A dispute is raised on the phone and settled in a corridor, and the customer is left with whatever
they remember of the call. This writes the answer as a page: what was disputed, the statement and
its period, what the office found, and what stands now, so the reply is a document rather than a
recollection.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
)
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@dataclass(frozen=True)
class DisputeFacts:
    """The dispute the answer is written for."""

    dispute_id: str
    statement_id: str
    raised_on: date
    status: str
    reason: str
    resolution: str | None
    period_start: date
    period_end: date
    closing_cents: int

    def payload(self) -> dict[str, object]:
        """The dispute as the JSON surface shows it."""
        return {
            "dispute": self.dispute_id,
            "statement": self.statement_id,
            "raised_on": self.raised_on.isoformat(),
            "status": self.status,
            "reason": self.reason,
            "resolution": self.resolution,
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "closing_cents": self.closing_cents,
        }


def dispute_party_id(connection: sqlite3.Connection, *, dispute_id: str) -> str:
    """The customer whose statement the dispute was raised on."""
    row = connection.execute(
        """
        SELECT s.party_id FROM statement_disputes AS d
        JOIN statements AS s ON s.id = d.statement_id
        WHERE d.id = :id
        """,
        {"id": dispute_id},
    ).fetchone()
    if row is None:
        raise InputError(
            f"no dispute matches {dispute_id!r}",
            code="dispute.not_found",
            dispute=dispute_id,
        )
    return str(row[0])


def dispute_answer(
    connection: sqlite3.Connection,
    *,
    dispute_id: str,
    party_code: str,
    party_name: str,
    on: date,
) -> tuple[str, DisputeFacts]:
    """The answer for one dispute, and the facts it is written from."""
    row = connection.execute(
        """
        SELECT d.id, d.statement_id, d.raised_on, d.status, d.reason, d.resolution_note,
               s.period_start, s.period_end, s.closing_value_cents
        FROM statement_disputes AS d
        JOIN statements AS s ON s.id = d.statement_id
        WHERE d.id = :id
        """,
        {"id": dispute_id},
    ).fetchone()
    if row is None:
        raise InputError(
            f"no dispute matches {dispute_id!r}",
            code="dispute.not_found",
            dispute=dispute_id,
        )
    facts = DisputeFacts(
        dispute_id=str(row[0]),
        statement_id=str(row[1]),
        raised_on=date.fromisoformat(str(row[2])),
        status=str(row[3]),
        reason=str(row[4]),
        resolution=None if row[5] is None else str(row[5]),
        period_start=date.fromisoformat(str(row[6])),
        period_end=date.fromisoformat(str(row[7])),
        closing_cents=int(row[8]),
    )
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Your query on the statement"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Query", facts.dispute_id),
                ("Raised", facts.raised_on.isoformat()),
                ("Statement", facts.statement_id),
                (
                    "Period",
                    f"{facts.period_start.isoformat()} to {facts.period_end.isoformat()}",
                ),
                ("Closing deposit", format_cents(facts.closing_cents)),
                ("Standing", facts.status),
            ]
        ),
        paragraph(f"What you raised: {facts.reason}"),
        paragraph(
            f"What we found: {facts.resolution}"
            if facts.resolution
            else "We are still working through this and will write again once we have."
        ),
    ]
    return (
        page(title=f"Statement query {party_code}", heading="Your query", lines=body),
        facts,
    )
