"""The letter that asks a customer to settle the statements already sent.

A statement is a bill, and a bill nobody chases is a donation. This writes the chase: every
statement issued to one customer that no collection has answered, what each came to, how long it has
been open, and the total the customer is being asked for, so the ask is one page rather than a phone
call somebody remembers to make.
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
    rows_table,
)
from tarekeep.domain.settlement_lag import payment_lags
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@dataclass(frozen=True)
class OpenStatement:
    """One statement nobody has paid against."""

    statement_id: str
    issued_on: date
    closing_cents: int

    def days_open(self, on: date) -> int:
        """Days since the statement went out."""
        return (on - self.issued_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement": self.statement_id,
            "issued_on": self.issued_on.isoformat(),
            "closing_cents": self.closing_cents,
            "days_open": self.days_open(on),
        }


def statement_chase(
    connection: sqlite3.Connection,
    *,
    party_code: str,
    party_name: str,
    on: date,
    since: date,
) -> tuple[str, tuple[OpenStatement, ...]]:
    """The chase for one customer's unpaid statements, and the statements it names."""
    open_statements = tuple(
        OpenStatement(
            statement_id=item.statement_id,
            issued_on=item.issued_on,
            closing_cents=item.closing_cents,
        )
        for item in payment_lags(connection, since=since, until=on)
        if item.party_code == party_code and item.paid_on is None
    )
    if not open_statements:
        raise InputError(
            f"{party_code} has no statement waiting to be settled since {since.isoformat()}",
            code="statement.none_open",
            party=party_code,
        )
    total = sum(item.closing_cents for item in open_statements)
    oldest = min(open_statements, key=lambda item: item.issued_on)
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        heading_line("Statements waiting to be settled"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Statements", str(len(open_statements))),
                ("Total", format_cents(total)),
                ("Oldest", f"since {oldest.issued_on.isoformat()}"),
            ]
        ),
        paragraph(
            "These are the statements we have sent and not yet been paid against. "
            "If any of them has been settled in the last few days, tell us and we will check it."
        ),
    ]
    body.extend(
        rows_table(
            ("STATEMENT", "ISSUED", "CLOSING", "DAYS OPEN"),
            [
                (
                    item.statement_id,
                    item.issued_on.isoformat(),
                    format_cents(item.closing_cents),
                    str(item.days_open(on)),
                )
                for item in open_statements
            ],
        )
    )
    return page(title=f"Statements open {party_code}", heading="Statements waiting", lines=body), (
        open_statements
    )
