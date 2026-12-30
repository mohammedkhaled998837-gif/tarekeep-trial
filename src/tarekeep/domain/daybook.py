"""The day book: what was entered today, and what was dated today.

The two lists are different questions and an operator needs both at a handover.
*Entered today* is what this shift put into the ledger, whatever date it carries;
*dated today* is what happened today, whenever it was entered. A docket typed in
on Monday for Saturday's delivery appears in the first list on Monday and in the
second on Saturday, and that is the point.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain import movements, payout_runs
from tarekeep.domain.refunds import refunds as refundable


@dataclass(frozen=True)
class DayEntry:
    """One movement, as the day book shows it."""

    movement_id: str
    kind: str
    type_code: str
    quantity: int
    occurred_on: date
    from_party: str
    to_party: str
    actor_name: str
    recorded_at: str


@dataclass(frozen=True)
class CashEntry:
    """One deposit settlement, as the day book shows it."""

    settlement_id: str
    kind: str
    party_code: str
    amount_cents: int
    occurred_on: date
    recorded_at: str
    actor_name: str
    reverses_settlement_id: str | None = None

    @property
    def is_correction(self) -> bool:
        """Whether this entry cancels an earlier one rather than moving new money."""
        return self.reverses_settlement_id is not None


@dataclass(frozen=True)
class DayBook:
    """One day of traffic, split by when it was entered and when it happened.

    The containers and the deposit cash are two halves of one day's work, so the day
    book carries both: a cashier closing up wants the movements and the money in the
    same page, not a movement list and a separate settlement report.
    """

    day: date
    entered: tuple[DayEntry, ...]
    dated: tuple[DayEntry, ...]
    cash_entered: tuple[CashEntry, ...] = ()
    cash_dated: tuple[CashEntry, ...] = ()
    corrections: tuple[DayEntry, ...] = ()

    @property
    def entered_quantity(self) -> int:
        """Containers this day's entries moved."""
        return sum(entry.quantity for entry in self.entered)

    @property
    def dated_quantity(self) -> int:
        """Containers that moved on this day, whenever they were entered."""
        return sum(entry.quantity for entry in self.dated)

    @property
    def corrected_quantity(self) -> int:
        """Containers whose movement was undone by an entry made this day.

        A correction is the shift admitting an entry was wrong. It is not traffic, so it
        sits apart from both lists: counting it as movement would make a day of fixing
        look like a day of business.
        """
        return sum(entry.quantity for entry in self.corrections)

    @property
    def cash_entered_cents(self) -> int:
        """Deposit money this day's entries moved: collected less refunded."""
        return sum(
            entry.amount_cents if entry.kind == "collected" else -entry.amount_cents
            for entry in self.cash_entered
        )

    @property
    def corrections_cents(self) -> int:
        """How much of the day's cash was a correction rather than new money.

        Counted on the money dated to the day, which is what a month-end reads: the
        same entry can also be in ``cash_entered``, and adding both would count it twice.
        """
        return sum(entry.amount_cents for entry in self.cash_dated if entry.is_correction)

    @property
    def cash_dated_cents(self) -> int:
        """Deposit money dated to this day, whenever it was entered."""
        return sum(
            entry.amount_cents if entry.kind == "collected" else -entry.amount_cents
            for entry in self.cash_dated
        )


_QUERY = """
    SELECT m.id AS movement_id, m.kind, t.code AS type_code, m.quantity,
           m.occurred_on, m.recorded_at,
           f.code AS from_party, o.code AS to_party, a.name AS actor_name
    FROM movements AS m
    JOIN container_types AS t ON t.id = m.type_id
    JOIN actors AS a ON a.id = m.actor_id
    LEFT JOIN parties AS f ON f.id = m.from_party_id
    LEFT JOIN parties AS o ON o.id = m.to_party_id
    WHERE {clause}
    ORDER BY m.recorded_at, m.id
"""


_CASH_QUERY = """
    SELECT s.id AS settlement_id, s.kind, p.code AS party_code, s.amount_cents,
           s.occurred_on, s.recorded_at, a.name AS actor_name,
           s.reverses_settlement_id
    FROM settlements AS s
    JOIN parties AS p ON p.id = s.party_id
    JOIN actors AS a ON a.id = s.recorded_by
    WHERE {clause}
    ORDER BY s.recorded_at, s.id
"""


def day_book(connection: sqlite3.Connection, *, day: date, party_id: str | None = None) -> DayBook:
    """The movements entered on a day, and the movements dated to it.

    ``party_id`` narrows the whole page to one customer: the counter answering "what
    happened with Acme today" should not have to read the depot's day and pick them out.
    """
    stamp = to_iso_date(day)
    movement_scope = (
        ""
        if party_id is None
        else " AND (m.from_party_id = :party_id OR m.to_party_id = :party_id)"
    )
    cash_scope = "" if party_id is None else " AND s.party_id = :party_id"
    parameters = {"day": stamp, "party_id": party_id}
    entered = connection.execute(
        _QUERY.format(clause="substr(m.recorded_at, 1, 10) = :day" + movement_scope),
        parameters,
    ).fetchall()
    dated = connection.execute(
        _QUERY.format(clause="m.occurred_on = :day" + movement_scope), parameters
    ).fetchall()
    cash_entered = connection.execute(
        _CASH_QUERY.format(clause="substr(s.recorded_at, 1, 10) = :day" + cash_scope),
        parameters,
    ).fetchall()
    cash_dated = connection.execute(
        _CASH_QUERY.format(clause="s.occurred_on = :day" + cash_scope), parameters
    ).fetchall()
    corrections = connection.execute(
        _QUERY.format(
            clause="m.reverses_movement_id IS NOT NULL AND substr(m.recorded_at, 1, 10) = :day"
            + movement_scope
        ),
        parameters,
    ).fetchall()
    return DayBook(
        day=day,
        entered=tuple(_entry(row) for row in entered),
        dated=tuple(_entry(row) for row in dated),
        cash_entered=tuple(_cash(row) for row in cash_entered),
        cash_dated=tuple(_cash(row) for row in cash_dated),
        corrections=tuple(_entry(row) for row in corrections),
    )


def _cash(row: sqlite3.Row) -> CashEntry:
    return CashEntry(
        settlement_id=str(row["settlement_id"]),
        kind=str(row["kind"]),
        party_code=str(row["party_code"]),
        amount_cents=int(row["amount_cents"]),
        occurred_on=date.fromisoformat(str(row["occurred_on"])),
        recorded_at=str(row["recorded_at"]),
        actor_name=str(row["actor_name"]),
        reverses_settlement_id=(
            None if row["reverses_settlement_id"] is None else str(row["reverses_settlement_id"])
        ),
    )


def _entry(row: sqlite3.Row) -> DayEntry:
    return DayEntry(
        movement_id=str(row["movement_id"]),
        kind=str(row["kind"]),
        type_code=str(row["type_code"]),
        quantity=int(row["quantity"]),
        occurred_on=date.fromisoformat(str(row["occurred_on"])),
        from_party=str(row["from_party"] or ""),
        to_party=str(row["to_party"] or ""),
        actor_name=str(row["actor_name"]),
        recorded_at=str(row["recorded_at"]),
    )


@dataclass(frozen=True)
class Handover:
    """One day, as the person taking over needs it: work done, money moved, exceptions.

    The day book answers "what was entered and what was dated". A handover also has to say
    what went wrong and what was let through - the corrections, the caps that were set
    aside, the refunds paid out - because those are the things the next shift inherits and
    cannot see from a list of movements.
    """

    book: DayBook
    overrides: int
    payouts: int
    payout_cents: int
    refundable_cents: int

    @property
    def day(self) -> date:
        return self.book.day

    @property
    def quiet(self) -> bool:
        """Whether anything at all happened: the first thing a handover says."""
        return bool(
            self.book.entered
            or self.book.dated
            or self.book.cash_entered
            or self.book.corrections
            or self.overrides
            or self.payouts
        )

    def payload(self) -> dict[str, object]:
        return {
            "day": self.day.isoformat(),
            "entered": len(self.book.entered),
            "dated": len(self.book.dated),
            "corrections": len(self.book.corrections),
            "corrected_quantity": self.book.corrected_quantity,
            "cash_entered_cents": self.book.cash_entered_cents,
            "cash_dated_cents": self.book.cash_dated_cents,
            "overrides": self.overrides,
            "payouts": self.payouts,
            "payout_cents": self.payout_cents,
            "refundable_cents": self.refundable_cents,
            "quiet": self.quiet,
        }


def handover(connection: sqlite3.Connection, *, day: date) -> Handover:
    """Read one day for the shift change: traffic, money, and what wants attention."""
    book = day_book(connection, day=day)
    paid = [run for run in payout_runs.runs(connection, since=day) if run[1] == day]
    return Handover(
        book=book,
        overrides=len(movements.cap_overrides(connection, period_start=day, period_end=day)),
        payouts=len(paid),
        payout_cents=sum(run[4] for run in paid),
        refundable_cents=refundable(connection, on=day).total_cents,
    )
