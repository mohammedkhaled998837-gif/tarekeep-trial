"""One screen that says whether the ledger needs attention today.

Every number here already has a report of its own. This one exists because the
morning question is not "what is exposure" but "is anything wrong": a pool that
does not balance, a count left open, a statement a late movement made stale, a
month nobody closed. Each line carries the command that answers it in full.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain import (
    ageing,
    movements,
    payout_runs,
    periods,
    settings,
    statement_disputes,
)
from tarekeep.domain.holding_queries import state_counts_as_of
from tarekeep.domain.period_review import post_close_changes
from tarekeep.domain.reconciliation import reconcile
from tarekeep.domain.refunds import refunds as refunds_due
from tarekeep.domain.statement_staleness import stale_statements
from tarekeep.domain.unposted_counts import unposted_counts
from tarekeep.money import format_cents


@dataclass(frozen=True)
class Overview:
    """The state of the ledger as one set of readings."""

    as_of: date
    exposure_cents: int
    containers: dict[str, int]
    aged_value_cents: int
    aged_quantity: int
    aged_loss_days: int
    open_counts: int
    stale_statements: int
    late_changes: int
    closed_periods: int
    promises_due: int
    open_disputes: int
    # A reading, not an alarm: a depot that records deposits as a balance and not as
    # cash would see this every morning, and a number nobody can act on today is noise.
    reconciliation_difference_cents: int
    reconciliation_parties_out: int
    refundable_cents: int = 0
    refunds_paid_cents: int = 0
    overrides: int = 0
    corrections: int = 0

    @property
    def money_leaving(self) -> bool:
        """Whether there is money waiting to go back: the first thing a counter asks."""
        return self.refundable_cents > 0

    @property
    def attention(self) -> tuple[str, ...]:
        """The readings that want a person, in the order they should be read."""
        items: list[str] = []
        if self.open_counts:
            items.append(f"{self.open_counts} count session(s) still open: counts list")
        if self.late_changes:
            items.append(f"{self.late_changes} movement(s) landed after a close: periods changes")
        if self.stale_statements:
            items.append(
                f"{self.stale_statements} statement(s) no longer current: statements stale"
            )
        if self.open_disputes:
            items.append(f"{self.open_disputes} dispute(s) on a statement: statements disputes")
        if self.refundable_cents:
            items.append(
                f"{format_cents(self.refundable_cents)} refundable: "
                f"reports refunds --as-of {self.as_of}"
            )
        if self.corrections:
            items.append(f"{self.corrections} movement(s) corrected today: reports reversals")
        if self.overrides:
            items.append(f"{self.overrides} issue(s) let past a cap today: reports overrides")
        if self.promises_due:
            items.append(
                f"{self.promises_due} promise(s) due or past their pickup day: reservations list"
            )
        if self.aged_quantity:
            items.append(
                f"{self.aged_quantity} container(s) past the {self.aged_loss_days}-day window: "
                f"reports aged-loss --as-of {self.as_of}"
            )
        return tuple(items)

    def payload(self) -> dict[str, object]:
        return {
            "as_of": self.as_of.isoformat(),
            "exposure_cents": self.exposure_cents,
            "containers": self.containers,
            "aged_value_cents": self.aged_value_cents,
            "aged_quantity": self.aged_quantity,
            "aged_loss_days": self.aged_loss_days,
            "open_counts": self.open_counts,
            "stale_statements": self.stale_statements,
            "late_changes": self.late_changes,
            "closed_periods": self.closed_periods,
            "promises_due": self.promises_due,
            "open_disputes": self.open_disputes,
            "reconciliation_difference_cents": self.reconciliation_difference_cents,
            "reconciliation_parties_out": self.reconciliation_parties_out,
            "refundable_cents": self.refundable_cents,
            "refunds_paid_cents": self.refunds_paid_cents,
            "overrides": self.overrides,
            "corrections": self.corrections,
            "attention": list(self.attention),
        }


def overview(connection: sqlite3.Connection, *, as_of: date) -> Overview:
    """Read the ledger once and say what it holds and what wants attention."""
    aged_rows = ageing.rows(connection, as_of=as_of)
    book = reconcile(connection, on=as_of)
    window = settings.aged_loss_days(connection)
    past_window = [row for row in aged_rows if row.age_days >= window]
    return Overview(
        as_of=as_of,
        exposure_cents=book.owed_cents,
        containers=state_counts_as_of(connection, on=as_of),
        aged_value_cents=sum(row.value_cents for row in past_window),
        aged_quantity=sum(row.quantity for row in past_window),
        aged_loss_days=window,
        open_counts=len(unposted_counts(connection, on=as_of)),
        stale_statements=len(stale_statements(connection)),
        late_changes=len(post_close_changes(connection)),
        closed_periods=sum(
            period.period_start <= as_of
            for period in periods.listing(connection, include_open=False)
        ),
        open_disputes=statement_disputes.open_count(connection),
        reconciliation_difference_cents=book.difference_cents,
        reconciliation_parties_out=book.parties_out,
        refundable_cents=refunds_due(connection, on=as_of).total_cents,
        refunds_paid_cents=sum(
            run[4] for run in payout_runs.runs(connection, since=as_of, until=as_of) if not run[5]
        ),
        overrides=len(movements.cap_overrides(connection, period_start=as_of, period_end=as_of)),
        corrections=len(movements.reversals(connection, period_start=as_of, period_end=as_of)),
        promises_due=int(
            connection.execute(
                """
                SELECT COUNT(*) FROM reservations
                WHERE pickup_on <= :day AND substr(created_at,1,10) <= :day
                  AND (closed_at IS NULL OR substr(closed_at,1,10) > :day)
                """,
                {"day": as_of.isoformat()},
            ).fetchone()[0]
        ),
    )
