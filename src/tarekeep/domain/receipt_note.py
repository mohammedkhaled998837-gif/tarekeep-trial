"""The receipt for one deposit payment.

Cash handed over at a counter is argued about weeks later, so the customer leaves with a page:
what they paid, on which day, for which account, and what the deposit stood at afterwards. The
number on the receipt is the one the ledger holds, which is what makes it worth keeping.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.letter_render import detail_list, heading_line, page, paragraph
from tarekeep.domain.settlement_queries import forfeited_as_of, live_settlement
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@dataclass(frozen=True)
class ReceiptFacts:
    """What one receipt says."""

    settlement_id: str
    party_code: str
    party_name: str
    kind: str
    amount_cents: int
    on: date
    reference: str | None
    held_cents: int


def receipt_note(connection: sqlite3.Connection, *, settlement_id: str) -> tuple[str, ReceiptFacts]:
    """The receipt for one settlement, and the facts on it."""
    row = connection.execute(
        """
        SELECT s.id, p.code, p.name, s.kind, s.amount_cents, s.occurred_on,
               s.reference, p.id, s.reverses_settlement_id
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.id = :id
        """,
        {"id": settlement_id},
    ).fetchone()
    if row is None:
        raise InputError(
            f"no settlement matches {settlement_id!r}",
            code="settlement.not_found",
            settlement=settlement_id,
        )
    if row[8] is not None:
        raise InputError(
            f"{settlement_id} corrects {row[8]}. Use parties settlements {row[1]} --corrections.",
            code="settlement.correction",
        )
    undone = connection.execute(
        "SELECT id, occurred_on FROM settlements WHERE reverses_settlement_id = ?", (row[0],)
    ).fetchone()
    if undone is not None:
        raise InputError(
            f"{row[0]} was taken back by {undone[0]} on {undone[1]}, so there is no receipt to "
            f"print. Use parties settlements {row[1]} --corrections.",
            code="settlement.taken_back",
            settlement=settlement_id,
        )
    held = connection.execute(
        f"""
        SELECT COALESCE(SUM(CASE WHEN kind = 'collected' THEN amount_cents ELSE 0 END), 0)
               - COALESCE(SUM(CASE WHEN kind = 'refunded' THEN amount_cents ELSE 0 END), 0)
        FROM settlements
        WHERE party_id = (SELECT party_id FROM settlements WHERE id = :id)
          AND {live_settlement("settlements", receipt=True)}
          AND (occurred_on < :on OR (occurred_on = :on AND id <= :id))
        """,
        {"id": settlement_id, "on": str(row[5])},
    ).fetchone()
    facts = ReceiptFacts(
        settlement_id=str(row[0]),
        party_code=str(row[1]),
        party_name=str(row[2]),
        kind=str(row[3]),
        amount_cents=int(row[4]),
        on=date.fromisoformat(str(row[5])),
        reference=None if row[6] is None else str(row[6]),
        held_cents=int(held[0] or 0)
        - forfeited_as_of(connection, on=date.fromisoformat(str(row[5])), party_id=str(row[7])),
    )
    body: list[str] = [
        paragraph(f"{facts.party_name} ({facts.party_code})"),
        paragraph(facts.on.isoformat()),
        heading_line("Deposit receipt"),
    ]
    body.extend(
        detail_list(
            [
                ("Receipt", facts.settlement_id),
                (
                    "What it was",
                    "deposit taken" if facts.kind == "collected" else "deposit refunded",
                ),
                ("Amount", format_cents(facts.amount_cents)),
                ("Their reference", facts.reference or "-"),
                ("Deposit held after this", format_cents(facts.held_cents)),
            ]
        )
    )
    body.append(paragraph("Keep this page against the statement."))
    title = f"Receipt {facts.settlement_id}"
    return page(title=title, heading="Deposit receipt", lines=body), facts
