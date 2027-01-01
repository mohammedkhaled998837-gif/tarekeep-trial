"""The page that tells a customer what the count at their site found.

A count is posted against the ledger and the customer hears nothing until the deposit on their next
statement has moved. This writes the result: what we expected to find, what we found and the
difference, per type, so the variance is on paper the day it is posted rather than a surprise a
month later.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date
from tarekeep.domain.count_value import count_prices
from tarekeep.domain.counts import CLOSED, POSTED, find
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@dataclass(frozen=True)
class CountResultLine:
    """One type the count looked at."""

    type_code: str
    expected: int
    counted: int | None
    rate_cents: int | None = 0
    priced_value: int = 0

    @property
    def variance(self) -> int | None:
        """What the count found against what the ledger expected."""
        if self.counted is None:
            return None
        return self.counted - self.expected

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "expected": self.expected,
            "counted": self.counted,
            "variance": self.variance,
            "rate_cents": self.rate_cents,
            "value_cents": self.value_cents,
        }

    @property
    def value_cents(self) -> int:
        """What the difference came to in deposit: short is owed, long is owed back."""
        if self.variance is None:
            return 0
        return self.priced_value


def count_result(
    connection: sqlite3.Connection,
    *,
    session_id: str,
    party_code: str,
    party_name: str,
    on: date,
) -> tuple[str, tuple[CountResultLine, ...]]:
    """The result page for one site's count, and the lines it reports."""
    session = find(connection, session_id)
    if session.location_party_id is None:
        raise InputError(
            f"count {session_id} is the depot's own, so there is no customer to write to",
            code="count.no_site",
            session=session_id,
        )
    if session.status not in (CLOSED, POSTED):
        raise InputError(
            f"count {session_id} is still open, so there is no result to report",
            code="count.still_open",
            session=session_id,
        )
    codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT id, code FROM container_types").fetchall()
    }
    stamped = connection.execute(
        "SELECT posted_at, closed_at FROM count_sessions WHERE id = ?", (session.id,)
    ).fetchone()
    priced_on = on
    for column in (
        stamped["posted_at"] if stamped else None,
        stamped["closed_at"] if stamped else None,
    ):
        if column:
            priced_on = parse_iso_date(str(column)[:10], field="count day")
            break
    results = []
    for line in session.lines:
        prices = count_prices(
            connection,
            session_id=session.id,
            type_id=line.type_id,
            party_id=session.location_party_id,
            variance=line.variance_quantity or 0,
            on=priced_on,
            posted=session.status == POSTED,
        )
        rates = {rate for _, rate in prices}
        results.append(
            CountResultLine(
                type_code=codes.get(line.type_id, line.type_id),
                expected=line.expected_quantity,
                counted=line.counted_quantity,
                rate_cents=next(iter(rates)) if len(rates) == 1 else None,
                priced_value=sum(q * r for q, r in prices),
            )
        )
    lines = tuple(results)
    short = sum(item.variance for item in lines if item.variance is not None and item.variance < 0)
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("What the count found"),
        *detail_list(
            [
                ("Count", session.id),
                ("Reported", on.isoformat()),
                ("Standing", session.status),
                ("Containers expected", str(sum(item.expected for item in lines))),
                ("Short against the ledger", str(abs(short))),
                (
                    "Deposit behind the difference"
                    if session.status == POSTED
                    else "Deposit behind the difference (estimate)",
                    format_cents(sum(item.value_cents for item in lines)),
                ),
            ]
        ),
        paragraph(
            "These are the quantities we counted at your site against what the ledger expected. "
            "A short line is stock the ledger still has out with you."
        ),
    ]
    body.extend(
        rows_table(
            ("TYPE", "EXPECTED", "COUNTED", "DIFFERENCE", "DEPOSIT"),
            [
                (
                    item.type_code,
                    str(item.expected),
                    "-" if item.counted is None else str(item.counted),
                    "-" if item.variance is None else f"{item.variance:+d}",
                    format_cents(item.value_cents),
                )
                for item in lines
            ],
        )
    )
    return page(
        title=f"Count result {party_code}", heading="What the count found", lines=body
    ), lines
