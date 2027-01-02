"""The letter a depot sends when deposit is owed and the stock is not coming back.

A phone call is forgotten and a letter is not. This writes one page: what the customer holds,
what it is worth at the rate they were charged, how long the oldest lot has been out, and what
the depot wants done about it.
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
from tarekeep.domain.settlement_queries import positions_as_of
from tarekeep.money import format_cents


@dataclass(frozen=True)
class DemandLine:
    """One lot the customer still holds."""

    type_code: str
    quantity: int
    issued_on: date
    rate_cents: int

    @property
    def value_cents(self) -> int:
        """What the lot carries at the rate it was charged."""
        return self.rate_cents * self.quantity


def demand_letter(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    party_code: str,
    party_name: str,
    on: date,
) -> tuple[str, tuple[DemandLine, ...], int]:
    """The letter for one customer, the lots it names on its day, and what is still to pay.

    A demand names what the customer was holding when it was written: a lot given back after
    the letter went out was still theirs to bring back on the day it names, and a letter that
    dropped it would leave the customer with a demand for less than they owed. What is still
    to pay counts the stock that was lost and the money already paid, like ``collection-run``.
    """
    type_codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT t.id, t.code FROM container_types AS t").fetchall()
    }
    lots = tuple(
        DemandLine(
            type_code=type_codes[holding.type_id],
            quantity=holding.quantity_outstanding,
            issued_on=holding.issued_on,
            rate_cents=holding.rate_cents,
        )
        for holding in outstanding_as_of(connection, on=on)
        if holding.party_id == party_id
    )
    total = sum(lot.value_cents for lot in lots)
    account = positions_as_of(connection, on=on).get(party_id)
    to_pay = 0 if account is None else max(0, -account.difference_cents)
    oldest = lots[0] if lots else None
    body: list[str] = [
        paragraph(f"{party_name} ({party_code})"),
        paragraph(f"{on.isoformat()}"),
        heading_line("Deposit outstanding"),
    ]
    if lots:
        body.append(
            paragraph(
                "Our records show the containers below are still with you. Please either bring "
                "them back or settle the deposit they carry."
            )
        )
    elif to_pay:
        body.append(
            paragraph(
                "No containers are still with you. The deposit on the ones that did not come "
                "back has not been paid in full. Please settle the amount below."
            )
        )
    body.extend(
        rows_table(
            ("TYPE", "QUANTITY", "ISSUED", "DAYS OUT", "VALUE"),
            [
                (
                    lot.type_code,
                    str(lot.quantity),
                    lot.issued_on.isoformat(),
                    str((on - lot.issued_on).days),
                    format_cents(lot.value_cents),
                )
                for lot in lots
            ],
        )
    )
    body.extend(
        detail_list(
            [
                ("Lots still out", str(len(lots))),
                ("Containers", str(sum(lot.quantity for lot in lots))),
                ("Deposit outstanding", format_cents(total)),
                ("Still to pay after your payments and losses", format_cents(to_pay)),
                (
                    "Oldest lot issued",
                    "-" if oldest is None else oldest.issued_on.isoformat(),
                ),
            ]
        )
    )
    if not lots and not to_pay:
        body.append(paragraph("Nothing is outstanding on this account."))
    body.append(paragraph("Issued by the depot. Keep this page with the containers."))
    title = f"Deposit outstanding - {party_code}"
    return page(title=title, heading="Deposit outstanding", lines=body), lots, to_pay
