"""One customer's account for one period: the page a dispute is argued from.

A statement says what a period was worth. It does not say what the customer's account
looked like on the day the argument started: what was owed at the beginning, what moved
in between, what was paid, what was corrected, and what is still open. That is the page
this builds, and it is built from the same reads the reports use so it cannot say
something the ledger does not.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain import settlements, statement_disputes, statement_reads
from tarekeep.domain.settlement_queries import live_refunded
from tarekeep.domain.statement_ledger import bucket_for, opening_value, period_lines
from tarekeep.spec.models import Statement, StatementDispute


@dataclass(frozen=True)
class PartyAccount:
    """What one party's deposit account did over a period, and where it stands now."""

    party_id: str
    code: str
    period_start: date
    period_end: date
    opening_value_cents: int
    issued_cents: int
    refunded_cents: int
    forfeited_cents: int
    containers_in: int
    containers_out: int
    cash_collected_cents: int
    cash_refunded_cents: int
    corrections_cents: int
    held_cents: int
    closing_value_cents: int
    refundable_cents: int
    payouts: tuple[tuple[str, date, int], ...]
    corrections: tuple[tuple[str, str, date, int], ...]
    overrides: int
    statements: tuple[Statement, ...]
    disputes: tuple[StatementDispute, ...]

    @property
    def open_disputes(self) -> int:
        """Claims still waiting for a decision."""
        return sum(1 for dispute in self.disputes if dispute.status == statement_disputes.OPEN)

    def payload(self) -> dict[str, object]:
        return {
            "party_id": self.party_id,
            "code": self.code,
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "opening_value_cents": self.opening_value_cents,
            "issued_cents": self.issued_cents,
            "refunded_cents": self.refunded_cents,
            "forfeited_cents": self.forfeited_cents,
            "closing_value_cents": self.closing_value_cents,
            "containers_in": self.containers_in,
            "containers_out": self.containers_out,
            "cash_collected_cents": self.cash_collected_cents,
            "cash_refunded_cents": self.cash_refunded_cents,
            "corrections_cents": self.corrections_cents,
            "held_cents": self.held_cents,
            "refundable_cents": self.refundable_cents,
            "corrections": [
                {
                    "reversal_id": reversal_id,
                    "original_id": original_id,
                    "occurred_on": occurred_on.isoformat(),
                    "quantity": quantity,
                }
                for reversal_id, original_id, occurred_on, quantity in self.corrections
            ],
            "overrides": self.overrides,
            "payouts": [
                {"run": run_id, "opened_on": opened_on.isoformat(), "paid_cents": paid}
                for run_id, opened_on, paid in self.payouts
            ],
            "statements": [statement.payload() for statement in self.statements],
            "disputes": [dispute.payload() for dispute in self.disputes],
            "open_disputes": self.open_disputes,
        }


def _movement_totals(
    connection: sqlite3.Connection, *, party_id: str, period_start: date, period_end: date
) -> tuple[int, int, int, int, int]:
    """The money and the containers a period's movements moved, from the ledger lines.

    ``bucket_for`` decides which column a movement belongs in, so this cannot drift from
    the statement: a movement that is not a statement line is not counted here either.
    """
    issued = refunded = forfeited = containers_in = containers_out = 0
    for line in period_lines(
        connection, party_id=party_id, period_start=period_start, period_end=period_end
    ):
        incoming = line.to_party_id == party_id
        if incoming:
            containers_in += line.quantity
        else:
            containers_out += line.quantity
        bucket = bucket_for(line.kind, incoming=incoming)
        if bucket == "issued":
            issued += line.value_cents
        elif bucket == "refunded":
            refunded += line.value_cents
        elif bucket == "forfeited":
            forfeited += line.value_cents
    return issued, refunded, forfeited, containers_in, containers_out


def _statements_for(
    connection: sqlite3.Connection, *, party_id: str, period_start: date, period_end: date
) -> tuple[Statement, ...]:
    """Statements issued for this party over the period, oldest first."""
    found = [
        statement
        for statement in statement_reads.issued_between(
            connection, period_start=period_start, period_end=period_end
        )
        if statement.party_id == party_id
    ]
    return tuple(found)


def build(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    code: str,
    period_start: date,
    period_end: date,
) -> PartyAccount:
    """The account page: opening, what moved, what was paid, and what is open."""
    opening = opening_value(connection, party_id=party_id, before=period_start)
    issued, refunded, forfeited, containers_in, containers_out = _movement_totals(
        connection, party_id=party_id, period_start=period_start, period_end=period_end
    )
    cash = settlements.position(connection, party_id=party_id, on=period_end)
    totals = settlements.period_totals(connection, period_start=period_start, period_end=period_end)
    collected = sum(taken for _, owner, taken, _ in totals if owner == party_id)
    handed_back = sum(given for _, owner, _, given in totals if owner == party_id)
    corrections = settlements.period_corrections(
        connection, period_start=period_start, period_end=period_end
    ).get(party_id, 0)
    owed_now = cash.liability_cents
    return PartyAccount(
        party_id=party_id,
        code=code,
        period_start=period_start,
        period_end=period_end,
        opening_value_cents=opening,
        issued_cents=issued,
        refunded_cents=refunded,
        forfeited_cents=forfeited,
        containers_in=containers_in,
        containers_out=containers_out,
        cash_collected_cents=collected,
        cash_refunded_cents=handed_back,
        corrections_cents=corrections,
        held_cents=cash.held_cents,
        closing_value_cents=opening + issued - refunded - forfeited,
        refundable_cents=max(0, cash.held_cents - owed_now),
        corrections=_corrections_for(
            connection, party_id=party_id, period_start=period_start, period_end=period_end
        ),
        overrides=_overrides_for(
            connection, party_id=party_id, period_start=period_start, period_end=period_end
        ),
        payouts=_payouts_for(
            connection, party_id=party_id, period_start=period_start, period_end=period_end
        ),
        statements=_statements_for(
            connection, party_id=party_id, period_start=period_start, period_end=period_end
        ),
        disputes=tuple(statement_disputes.disputes(connection, party_id=party_id)),
    )


def closing_matches_the_lots(
    account: PartyAccount, exposure_cents_now: int, *, today: date
) -> bool:
    """Whether the closing figure this page computed is the liability the lots show.

    The page adds up the movements; the exposure counts the lots. Both describe the same
    deposit, and a period that ends today or later has to land on the same number, or one
    of the two is wrong and the customer is about to be told a figure nobody can defend.
    A past period is not asked: the lots have moved since.
    """
    if account.period_end < today:
        return True
    return account.closing_value_cents == exposure_cents_now


def _payouts_for(
    connection: sqlite3.Connection, *, party_id: str, period_start: date, period_end: date
) -> tuple[tuple[str, date, int], ...]:
    """Refund runs that paid this party inside the period, oldest first.

    The account page is the page a dispute is argued from, and "we already sent that
    back" is one of the arguments: it belongs on the page with the day and the run.
    """
    rows = connection.execute(
        f"""
        SELECT r.id AS run_id, r.opened_on AS opened_on, SUM(s.amount_cents) AS paid
        FROM settlements AS s
        JOIN payout_runs AS r ON r.id = s.payout_run_id
        WHERE s.party_id = :party_id
          AND s.occurred_on >= :period_start AND s.occurred_on <= :period_end
          AND {live_refunded("s", ":period_end")}
        GROUP BY r.id
        ORDER BY r.opened_on, r.id
        """,
        {
            "party_id": party_id,
            "period_start": period_start.isoformat(),
            "period_end": period_end.isoformat(),
        },
    ).fetchall()
    return tuple(
        (str(row["run_id"]), date.fromisoformat(str(row["opened_on"])), int(row["paid"]))
        for row in rows
    )


def _corrections_for(
    connection: sqlite3.Connection, *, party_id: str, period_start: date, period_end: date
) -> tuple[tuple[str, str, date, int], ...]:
    """Movements this party was part of that the period corrected, oldest first.

    A dispute usually starts with "you charged me for something we never took", and the
    answer is sometimes "you are right, we already corrected it". The page has to carry
    that, with the docket it corrects.
    """
    rows = connection.execute(
        """
        SELECT r.id AS reversal_id, r.reverses_movement_id AS original_id,
               r.occurred_on AS occurred_on, r.quantity AS quantity
        FROM movements AS r
        WHERE r.reverses_movement_id IS NOT NULL
          AND (r.to_party_id = :party_id OR r.from_party_id = :party_id)
          AND r.occurred_on >= :period_start AND r.occurred_on <= :period_end
        ORDER BY r.occurred_on, r.id
        """,
        {
            "party_id": party_id,
            "period_start": period_start.isoformat(),
            "period_end": period_end.isoformat(),
        },
    ).fetchall()
    return tuple(
        (
            str(row["reversal_id"]),
            str(row["original_id"]),
            date.fromisoformat(str(row["occurred_on"])),
            int(row["quantity"]),
        )
        for row in rows
    )


def _overrides_for(
    connection: sqlite3.Connection, *, party_id: str, period_start: date, period_end: date
) -> int:
    """How many issues to this party were let past its cap inside the period."""
    total = connection.execute(
        """
        SELECT count(*) FROM movements
        WHERE to_party_id = :party_id
          AND over_cap_note IS NOT NULL
          AND occurred_on >= :period_start AND occurred_on <= :period_end
        """,
        {
            "party_id": party_id,
            "period_start": period_start.isoformat(),
            "period_end": period_end.isoformat(),
        },
    ).fetchone()[0]
    return int(total)
