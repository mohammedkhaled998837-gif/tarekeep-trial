"""The page that tells a customer their agreed deposit rate is changing.

A rate agreed over the phone becomes a charge on a statement six weeks later, and the customer who
was told "we will do it for four" reads five. This writes the change in writing: the type, the day
it starts, what it was and what it becomes, so the agreement is on paper before the invoice is.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.money import format_cents


@dataclass(frozen=True)
class RateChange:
    """One agreed rate, the day it starts and what it replaced."""

    type_code: str
    effective_from: date
    before_cents: int | None
    after_cents: int

    @property
    def difference_cents(self) -> int:
        """How much the rate moved."""
        return self.after_cents - (self.before_cents or 0)

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "effective_from": self.effective_from.isoformat(),
            "before_cents": self.before_cents,
            "after_cents": self.after_cents,
            "difference_cents": self.difference_cents,
        }


def rate_change_letter(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    since: date,
    on: date,
) -> tuple[str, tuple[RateChange, ...]]:
    """The letter for one customer's rate changes from a day, and the changes it names."""
    rows = connection.execute(
        """
        SELECT t.code, r.container_type_id, r.effective_from, r.deposit_cents
        FROM party_rates AS r
        JOIN container_types AS t ON t.id = r.container_type_id
        WHERE r.party_id = :party
        ORDER BY r.container_type_id, r.effective_from, r.recorded_at
        """,
        {"party": party_id},
    ).fetchall()
    history: dict[str, list[tuple[str, str, int]]] = {}
    for code, type_id, effective, cents in rows:
        history.setdefault(str(type_id), []).append((str(code), str(effective), int(cents)))
    changes: list[RateChange] = []
    for entries in history.values():
        previous: int | None = None
        for code, effective, cents in entries:
            if effective >= to_iso_date(since):
                changes.append(
                    RateChange(
                        type_code=code,
                        effective_from=date.fromisoformat(effective),
                        before_cents=previous,
                        after_cents=cents,
                    )
                )
            previous = cents
    changes.sort(key=lambda item: (item.effective_from, item.type_code))
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Your agreed deposit rates"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("From", since.isoformat()),
                ("Changes", str(len(changes))),
            ]
        ),
        paragraph(
            "These are the deposit rates we have agreed with you and the day each one starts. "
            "The rate on a container is the one in force on the day it was issued."
        ),
    ]
    if changes:
        body.extend(
            rows_table(
                ("TYPE", "FROM", "BEFORE", "AFTER", "CHANGE"),
                [
                    (
                        item.type_code,
                        item.effective_from.isoformat(),
                        format_cents(item.before_cents) if item.before_cents is not None else "-",
                        format_cents(item.after_cents),
                        format_cents(item.difference_cents),
                    )
                    for item in changes
                ],
            )
        )
    else:
        body.append(paragraph("No rate of yours has changed since that day."))
    return (
        page(title=f"Deposit rates {party_code}", heading="Agreed deposit rates", lines=body),
        tuple(changes),
    )
