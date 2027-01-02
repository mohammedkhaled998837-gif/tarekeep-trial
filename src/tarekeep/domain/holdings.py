"""Deposit holdings: what the operator owes back, and at which price.

The read helpers live in :mod:`tarekeep.domain.holding_queries` and the two dataclasses
in :mod:`tarekeep.domain.holding_types`, so this module holds only the write path.

An issue opens a holding: a quantity, the rate in force that day, and the date
it left. Returns and losses consume holdings oldest first, so a customer who
has been sending kegs back for a year gets the rate they actually paid, not
today's rate. That is why the ledger tracks holdings rather than a balance.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import _holding, liability_as_of, open_holdings
from tarekeep.domain.holding_types import Consumption, Holding
from tarekeep.domain.party_limits import limit_in_force
from tarekeep.errors import NotFoundError, RuleViolation
from tarekeep.identifiers import HOLDING
from tarekeep.money import format_cents
from tarekeep.store.sequences import next_identifier


def limit_breach(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    additional_cents: int,
    on: date,
) -> tuple[int, int] | None:
    """The cap a party had on a day and the holding that would cross it, or ``None``.

    The callers differ on what to do with a breach - an issue may be allowed over it with
    a reason, a transfer may not - so the reading is separate from the refusal.
    """
    limit = limit_in_force(connection, party_id=party_id, on=on)
    if limit is None:
        return None
    current = sum(
        value
        for (held_party_id, _), (_, value) in liability_as_of(connection, on=on).items()
        if held_party_id == party_id
    )
    if current + additional_cents <= limit:
        return None
    return limit, current


def require_within_limit(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    additional_cents: int,
    on: date,
) -> None:
    """Refuse liability that would take a party past the cap it had on that day.

    The cap is read as it stood on the day of the movement, and the holding it is
    measured against is that day's, for the same reason the reports read a day: an
    issue dated in November was refused or allowed by November's cap, and a cap raised
    since must not retroactively refuse it. A party whose cap started later had none
    that day, so nothing to exceed.
    """
    breach = limit_breach(connection, party_id=party_id, additional_cents=additional_cents, on=on)
    if breach is None:
        return
    limit, current = breach
    row = connection.execute("SELECT code FROM parties WHERE id = ?", (party_id,)).fetchone()
    code = str(row["code"]) if row is not None else party_id
    raise RuleViolation(
        f"{code} would carry {format_cents(current + additional_cents)} of deposit on "
        f"{to_iso_date(on)}, over its limit of {format_cents(limit)}",
        code="party.limit_exceeded",
        party=code,
        on=to_iso_date(on),
        limit_cents=limit,
        current_cents=current,
        requested_cents=additional_cents,
    )


def open_holding(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    type_id: str,
    issue_movement_id: str,
    rate_cents: int,
    quantity: int,
    issued_on: date,
    acquired_on: date | None = None,
) -> Holding:
    """Record the deposit a fresh issue creates.

    ``issued_on`` is when the deposit started running and is what ageing and the
    write-off window measure. ``acquired_on`` is the day this party took the lot on,
    which is the issue date for an issue and the transfer or reversal date when the
    lot changes hands: a statement for a period before the change must not already
    count a lot the party did not hold yet.
    """
    if quantity <= 0:
        raise RuleViolation(
            "a holding must cover at least one container",
            code="holding.empty",
            quantity=quantity,
        )
    holding_id = next_identifier(connection, HOLDING)
    connection.execute(
        """
        INSERT INTO deposit_holdings
            (id, party_id, type_id, issue_movement_id, rate_cents, quantity_issued,
             quantity_outstanding, issued_on, acquired_on, closed_on)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
        """,
        (
            holding_id,
            party_id,
            type_id,
            issue_movement_id,
            rate_cents,
            quantity,
            quantity,
            to_iso_date(issued_on),
            to_iso_date(issued_on if acquired_on is None else acquired_on),
        ),
    )
    return Holding(
        id=holding_id,
        party_id=party_id,
        type_id=type_id,
        issue_movement_id=issue_movement_id,
        rate_cents=rate_cents,
        quantity_issued=quantity,
        quantity_outstanding=quantity,
        issued_on=issued_on,
        acquired_on=issued_on if acquired_on is None else acquired_on,
        closed_on=None,
    )


def consume(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    type_id: str,
    quantity: int,
    movement_id: str,
    on: date,
) -> list[Consumption]:
    """Take ``quantity`` out of a party's lots, oldest first.

    Refuses rather than going negative: a return of more containers than the
    party was issued is a counting error the operator has to resolve, not
    something to absorb quietly.
    """
    if quantity <= 0:
        raise RuleViolation(
            "a movement must cover at least one container",
            code="movement.empty_quantity",
            quantity=quantity,
        )
    remaining = quantity
    taken: list[Consumption] = []
    lots = open_holdings(connection, party_id=party_id, type_id=type_id)
    for holding in lots:
        if remaining == 0:
            break
        if holding.acquired_on > on:
            continue
        take = min(remaining, holding.quantity_outstanding)
        left = holding.quantity_outstanding - take
        connection.execute(
            """
            UPDATE deposit_holdings
            SET quantity_outstanding = ?, closed_on = ?
            WHERE id = ?
            """,
            (left, None if left else to_iso_date(on), holding.id),
        )
        connection.execute(
            """
            INSERT INTO holding_consumptions (holding_id, movement_id, quantity)
            VALUES (?, ?, ?)
            ON CONFLICT (holding_id, movement_id)
            DO UPDATE SET quantity = quantity + excluded.quantity
            """,
            (holding.id, movement_id, take),
        )
        taken.append(
            Consumption(
                holding_id=holding.id,
                quantity=take,
                rate_cents=holding.rate_cents,
                issued_on=holding.issued_on,
            )
        )
        remaining -= take
    if remaining:
        raise RuleViolation(
            _too_few(lots, quantity=quantity, on=on),
            code="holding.insufficient",
            party_id=party_id,
            type_id=type_id,
            requested=quantity,
            available=quantity - remaining,
        )
    return taken


def _too_few(lots: list[Holding], *, quantity: int, on: date) -> str:
    """Say what is really held, and the first day the movement fits when a later one does."""

    def out_by(day: date) -> int:
        return sum(lot.quantity_outstanding for lot in lots if lot.acquired_on <= day)

    held = out_by(date.max)
    if held < quantity:
        return f"the party holds {held} of that type, not {quantity}"
    fits = next(day for day in sorted(lot.acquired_on for lot in lots) if out_by(day) >= quantity)
    return (
        f"the party holds {held} of that type, but only {out_by(on)} of them went out by "
        f"{to_iso_date(on)}. Use --on {to_iso_date(fits)} or later, and keep the day on the "
        "paper in --note"
    )


def consume_from(
    connection: sqlite3.Connection,
    *,
    holding_id: str,
    quantity: int,
    movement_id: str,
    on: date,
) -> Consumption:
    """Take the quantity out of one named lot, refusing to touch any other.

    A return consumes the oldest lot, which is the right rule for a party handing
    containers back. A reversal is not that: it undoes one issue, so it has to take
    the lot that issue opened, or an older lot would be closed in its place.
    """
    if quantity <= 0:
        raise RuleViolation(
            "a movement must cover at least one container",
            code="movement.empty_quantity",
            quantity=quantity,
        )
    row = connection.execute(
        """
        SELECT id, party_id, type_id, issue_movement_id, rate_cents, quantity_issued,
               quantity_outstanding, issued_on, acquired_on, closed_on
        FROM deposit_holdings WHERE id = ?
        """,
        (holding_id,),
    ).fetchone()
    if row is None:  # pragma: no cover - the caller holds the lot
        raise NotFoundError(
            "no holding matches that id",
            code="holding.not_found",
            holding_id=holding_id,
        )
    holding = _holding(row)
    if quantity > holding.quantity_outstanding:
        raise RuleViolation(
            f"that lot holds {holding.quantity_outstanding}, not {quantity}",
            code="holding.insufficient",
            holding_id=holding_id,
            requested=quantity,
            available=holding.quantity_outstanding,
        )
    left = holding.quantity_outstanding - quantity
    connection.execute(
        "UPDATE deposit_holdings SET quantity_outstanding = ?, closed_on = ? WHERE id = ?",
        (left, None if left else to_iso_date(on), holding.id),
    )
    connection.execute(
        """
        INSERT INTO holding_consumptions (holding_id, movement_id, quantity)
        VALUES (?, ?, ?)
        ON CONFLICT (holding_id, movement_id)
        DO UPDATE SET quantity = quantity + excluded.quantity
        """,
        (holding.id, movement_id, quantity),
    )
    return Consumption(
        holding_id=holding.id,
        quantity=quantity,
        rate_cents=holding.rate_cents,
        issued_on=holding.issued_on,
    )
