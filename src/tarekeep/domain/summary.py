"""One period, as a management summary.

The other reports answer one question each; this one reads the month end to end
for the person who signs it off: what moved, what was issued, what was lost, and
what the book was worth at the start and at the end. Every figure comes from the
report that owns it, including the closing value, which is reconstructed from the
holdings as they stood on the last day rather than read from today's balance.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from tarekeep.clock import to_iso_date
from tarekeep.domain import losses as loss_report
from tarekeep.domain import movements, payout_runs, period_review
from tarekeep.domain.parties import list_parties
from tarekeep.domain.refunds import refunds as refundable
from tarekeep.domain.settlement_queries import forfeited_as_of
from tarekeep.domain.statement_ledger import opening_value
from tarekeep.errors import InputError


@dataclass(frozen=True)
class PeriodSummary:
    """What one period held, from the opening balance to the closing one."""

    period_start: date
    period_end: date
    opening_cents: int
    closing_cents: int
    movements: int
    quantity: int
    by_kind: dict[str, int]
    statements: int
    parties: int
    loss_quantity: int
    loss_cents: int
    late_changes: int
    payout_runs: int
    payout_cents: int
    refundable_cents: int
    overrides: int
    forfeited_cents: int
    reversals: int = 0

    @property
    def moved_cents(self) -> int:
        """How much the book changed over the period."""
        return self.closing_cents - self.opening_cents

    def payload(self) -> dict[str, object]:
        return {
            "period_start": to_iso_date(self.period_start),
            "period_end": to_iso_date(self.period_end),
            "opening_cents": self.opening_cents,
            "closing_cents": self.closing_cents,
            "moved_cents": self.moved_cents,
            "movements": self.movements,
            "quantity": self.quantity,
            "by_kind": self.by_kind,
            "statements": self.statements,
            "parties": self.parties,
            "loss_quantity": self.loss_quantity,
            "loss_cents": self.loss_cents,
            "late_changes": self.late_changes,
            "payout_runs": self.payout_runs,
            "payout_cents": self.payout_cents,
            "forfeited_cents": self.forfeited_cents,
            "refundable_cents": self.refundable_cents,
            "overrides": self.overrides,
            "reversals": self.reversals,
        }


def summarise(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> PeriodSummary:
    """Read one period as a summary, with its opening and closing balances."""
    if period_end < period_start:
        raise InputError(
            "the period ends before it starts",
            code="report.period_out_of_order",
            since=to_iso_date(period_start),
            until=to_iso_date(period_end),
        )
    bounds = {"start": to_iso_date(period_start), "end": to_iso_date(period_end)}
    kinds = connection.execute(
        """
        SELECT kind, COUNT(*) AS movements, SUM(quantity) AS quantity
        FROM movements
        WHERE occurred_on BETWEEN :start AND :end
        GROUP BY kind
        ORDER BY kind
        """,
        bounds,
    ).fetchall()
    statements = connection.execute(
        """
        SELECT COUNT(*) AS total, COUNT(DISTINCT party_id) AS parties
        FROM statements
        WHERE status = 'issued'
          AND period_start <= :end AND period_end >= :start
        """,
        bounds,
    ).fetchone()
    found_losses = loss_report.losses(connection, period_start=period_start, period_end=period_end)
    # The late changes are the ones the review lists, counted here rather than
    # queried again: two queries for one number is how a summary and the report
    # beside it come to disagree about the same month.
    late = sum(
        1
        for change in period_review.post_close_changes(connection)
        if period_start <= change.occurred_on <= period_end
    )
    # Everybody on the book, switched off or not: an account closed in December still
    # owed what it owed in November.
    everybody = list_parties(connection, include_inactive=True)
    day_after_end = period_end + timedelta(days=1)
    opening = sum(
        opening_value(connection, party_id=party.id, before=period_start) for party in everybody
    )
    closing = sum(
        opening_value(connection, party_id=party.id, before=day_after_end) for party in everybody
    )
    # The money that left the business, and the guards that were set aside: a period end
    # that says what the book was worth without saying what was paid back and what was let
    # past a cap leaves the two questions an owner asks to a second report.
    paid_out = [
        run
        for run in payout_runs.runs(connection, since=period_start, until=period_end)
        if not run[5]
    ]
    return PeriodSummary(
        period_start=period_start,
        period_end=period_end,
        opening_cents=opening,
        closing_cents=closing,
        movements=sum(int(row["movements"]) for row in kinds),
        quantity=sum(int(row["quantity"]) for row in kinds),
        by_kind={str(row["kind"]): int(row["movements"]) for row in kinds},
        statements=int(statements["total"]),
        parties=int(statements["parties"]),
        loss_quantity=found_losses.quantity,
        loss_cents=found_losses.value_cents,
        late_changes=late,
        payout_runs=len(paid_out),
        payout_cents=sum(run[4] for run in paid_out),
        forfeited_cents=forfeited_as_of(connection, on=period_end),
        refundable_cents=refundable(connection, on=period_end).total_cents,
        overrides=len(
            movements.cap_overrides(connection, period_start=period_start, period_end=period_end)
        ),
        reversals=len(
            movements.reversals(connection, period_start=period_start, period_end=period_end)
        ),
    )
