"""Posting a closed count: the variances, the movements and the money.

A variance is only a number until it is posted. Posting turns each line into one
movement and, at a customer's site, into deposit money: a shortfall consumes the
oldest holdings and forfeits their value, a surplus opens a holding at the rate in
force on the day the count is booked. The actor who opened the count cannot post
it, so a difference is always seen by a second person before it reaches the
ledger.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock, to_timestamp
from tarekeep.domain import audit, movement_records, party_rates, pool_balances
from tarekeep.domain.counts import (
    CLOSED,
    OPEN,
    POSTED,
    CountLine,
    CountSession,
    find,
    require_closed,
)
from tarekeep.domain.holdings import consume, open_holding, require_within_limit
from tarekeep.domain.party_lookup import require_active_party
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import Capability, MovementKind, PartyRole
from tarekeep.spec.models import Actor


def post(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    session_id: str,
    on: date,
    over_promise: str | None = None,
) -> tuple[str, ...]:
    """Turn each variance into a movement, signed by someone other than the counter."""
    require_capability(actor, Capability.POST_COUNT)
    session = require_closed(connection, session_id)
    if session.location_party_id:
        party = require_active_party(connection, session.location_party_id)
        if party.role is not PartyRole.CUSTOMER:
            raise RuleViolation("a customer count needs a customer", code="count.not_customer")
    differing = [
        line
        for line in session.lines
        if line.variance_quantity is not None and line.variance_quantity != 0
    ]
    if differing and actor.id == session.opened_by:
        raise RuleViolation(
            "the actor who opened the count cannot post its variances",
            code="count.segregation_of_duties",
            session=session.id,
        )
    movements: list[str] = []
    for line in differing:
        actual = pool_balances.balance_at(
            connection,
            type_id=line.type_id,
            party_id=session.location_party_id,
        )
        if actual != line.expected_quantity:
            raise RuleViolation(
                f"stock changed since {session.id} opened ({line.expected_quantity} to {actual}). "
                f'Use counts cancel {session.id} --reason "stock changed" and take a fresh count.',
                code="count.stock_changed",
                session=session.id,
            )
        movements.append(
            _post_line(
                connection,
                clock,
                actor=actor,
                session=session,
                line=line,
                on=on,
                over_promise=over_promise,
            )
        )
    connection.execute(
        "UPDATE count_sessions SET status = ?, posted_at = ?, posted_by = ? WHERE id = ?",
        (POSTED, to_timestamp(clock.now()), actor.id, session.id),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="count.post",
        entity_type="count_session",
        entity_id=session.id,
        before={"status": session.status},
        after={"status": POSTED, "movements": list(movements)},
    )
    return tuple(movements)


def _post_site_variance(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    session: CountSession,
    line: CountLine,
    on: date,
    variance: int,
) -> str:
    """A variance on the operator's own site: the pool moves, nothing else does."""
    movement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.ADJUST,
        type_id=line.type_id,
        quantity=abs(variance),
        from_party_id=None,
        to_party_id=None,
        occurred_on=on,
        reference=f"count {session.id}",
        adjust_delta=variance,
    )
    pool_balances.adjust(connection, type_id=line.type_id, party_id=None, delta=variance)
    return movement.id


def _post_shortage(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    session: CountSession,
    line: CountLine,
    on: date,
    variance: int,
    party_id: str,
) -> str:
    """Fewer containers at a party than the ledger says: a loss, and its deposit with it."""
    movement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.LOSS,
        type_id=line.type_id,
        quantity=abs(variance),
        from_party_id=party_id,
        to_party_id=None,
        occurred_on=on,
        reference=f"count {session.id}",
    )
    pool_balances.adjust(connection, type_id=line.type_id, party_id=party_id, delta=variance)
    consume(
        connection,
        party_id=party_id,
        type_id=line.type_id,
        quantity=abs(variance),
        movement_id=movement.id,
        on=on,
    )
    return movement.id


def _post_surplus(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    over_promise: str | None,
    actor: Actor,
    session: CountSession,
    line: CountLine,
    on: date,
    variance: int,
    party_id: str,
) -> str:
    """More containers at a party than the ledger says: an issue, and a lot for it."""
    quantity = abs(variance)
    loss = connection.execute(
        f"""SELECT m.id,m.quantity,p.code,t.code FROM movements m
            JOIN parties p ON p.id=m.from_party_id JOIN container_types t ON t.id=m.type_id
            WHERE m.from_party_id=? AND m.type_id=? AND m.kind='loss'
            AND {movement_records.live_movement("m")}
            ORDER BY m.quantity=? DESC,m.occurred_on DESC,m.id DESC LIMIT 1""",
        (party_id, line.type_id, quantity),
    ).fetchone()
    if loss:
        recovery_day = clock.now().date()
        remainder = int(loss[1]) - quantity
        follow = (
            f" Then record the smaller loss with movements loss --party {loss[2]} "
            f"--type {loss[3]} --quantity {remainder} --on {recovery_day}."
            if remainder > 0
            else ""
        )
        raise RuleViolation(
            f"{loss[2]} has an open loss of {loss[1]} {loss[3]}. If found, use "
            f'movements reverse {loss[0]} --on {recovery_day} --reason "found at count".'
            f"{follow} Cancel the outdated count with counts cancel {session.id} "
            '--reason "recount". Then count again.',
            code="count.open_loss",
            movement=loss[0],
        )
    rate = party_rates.charge_cents(connection, party_id=party_id, type_id=line.type_id, on=on)
    require_within_limit(
        connection,
        party_id=party_id,
        additional_cents=quantity * rate,
        on=on,
    )
    movement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.ISSUE,
        over_promise=over_promise,
        type_id=line.type_id,
        quantity=quantity,
        from_party_id=None,
        to_party_id=party_id,
        occurred_on=on,
        reference=f"count {session.id}",
    )
    pool_balances.adjust(connection, type_id=line.type_id, party_id=party_id, delta=variance)
    # the containers came from the operator's own site, so the site gives them up too
    pool_balances.adjust(connection, type_id=line.type_id, party_id=None, delta=-quantity)
    open_holding(
        connection,
        party_id=party_id,
        type_id=line.type_id,
        issue_movement_id=movement.id,
        rate_cents=rate,
        quantity=quantity,
        issued_on=on,
    )
    return movement.id


def _post_line(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    over_promise: str | None,
    actor: Actor,
    session: CountSession,
    line: CountLine,
    on: date,
) -> str:
    """Post one line's variance as a movement plus the deposit it carries."""
    variance = 0 if line.variance_quantity is None else line.variance_quantity
    party_id = session.location_party_id
    if party_id is None:
        return _post_site_variance(
            connection, clock, actor=actor, session=session, line=line, on=on, variance=variance
        )
    if variance < 0:
        return _post_shortage(
            connection,
            clock,
            actor=actor,
            session=session,
            line=line,
            on=on,
            variance=variance,
            party_id=party_id,
        )
    return _post_surplus(
        connection,
        clock,
        over_promise=over_promise,
        actor=actor,
        session=session,
        line=line,
        on=on,
        variance=variance,
        party_id=party_id,
    )


def cancel(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    session_id: str,
    reason: str,
) -> CountSession:
    """Keep an outdated count for review, whether it was still open or already frozen."""
    require_capability(actor, Capability.POST_COUNT)
    session = find(connection, session_id)
    if session.status not in (OPEN, CLOSED):
        raise RuleViolation(
            f"count {session.id} is {session.status}, so it cannot be cancelled",
            code="count.not_cancellable",
            session=session.id,
            status=session.status,
        )
    if actor.id == session.opened_by:
        raise RuleViolation(
            f"another actor must cancel count {session.id}",
            code="count.segregation_of_duties",
        )
    if not reason.strip():
        raise RuleViolation("give a reason for cancelling the count", code="count.missing_reason")
    connection.execute("UPDATE count_sessions SET status = 'cancelled' WHERE id = ?", (session.id,))
    audit.record(
        connection,
        clock,
        actor=actor,
        action="count.cancel",
        entity_type="count_session",
        entity_id=session.id,
        before={"status": session.status},
        after={"status": "cancelled", "reason": reason.strip()},
    )
    return find(connection, session.id)
