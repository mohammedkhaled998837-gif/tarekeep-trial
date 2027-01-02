"""Reversing a movement that was recorded wrongly.

Dockets get entered against the wrong party, or with the wrong count. The tool
never edits history: a reversal records the opposite movement, signed, with the
original named in its reference, so the ledger shows both what was claimed and
what corrected it.

An issue, return, transfer or loss can be reversed while nothing else has
happened to the containers or lots it touched. Once a keg has moved on, undoing
the movement that sent it out is not a correction, it is a different story, and
the operator has to record it as one.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import movement_records, periods, pool_balances, reservation_closing
from tarekeep.domain.containers import require_container, transition
from tarekeep.domain.holdings import consume_from, open_holding, require_within_limit
from tarekeep.domain.movement_custody import send_out
from tarekeep.domain.movement_reversal_kinds import (
    refuse_second_reversal,
    require_untouched_lot,
    reverse_return,
    reverse_transfer,
)
from tarekeep.domain.movement_targets import party_of, require_held_by, resolve
from tarekeep.domain.parties import require_party
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.transitions import next_state
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import Capability, ContainerState, MovementKind
from tarekeep.spec.models import Actor, Container, Movement, Party

REVERSIBLE = frozenset(
    {MovementKind.ISSUE, MovementKind.RETURN, MovementKind.TRANSFER, MovementKind.LOSS}
)


def reverse(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    movement_id: str,
    reason: str,
    on: date | None = None,
) -> Movement:
    """Record the opposite of an issue or a return, naming the original.

    The reversal is dated the day the original happened by default, which keeps a
    correction beside the entry it corrects. When that day is in a closed period
    the operator passes ``on`` and books it in the open month instead: the
    original month has already been reported, and changing it now would edit
    figures someone reconciled against.

    A promise the issue had kept is open again, or expired when its day has passed.
    """
    reversal = _reverse(
        connection, clock, actor=actor, movement_id=movement_id, reason=reason, on=on
    )
    reservation_closing.reopen_for_cancelled_issue(
        connection, clock, actor=actor, movement_id=movement_id.strip()
    )
    return reversal


def _reverse(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    movement_id: str,
    reason: str,
    on: date | None,
) -> Movement:
    """Record the opposite movement, and leave any promise to the caller."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    if not reason.strip():
        raise RuleViolation(
            "a reversal needs a reason",
            code="movement.missing_reason",
            movement=movement_id,
        )
    original = movement_records.by_id(connection, movement_id)
    if original.kind not in REVERSIBLE:
        raise RuleViolation(
            f"a {original.kind.value} movement cannot be reversed",
            code="movement.not_reversible",
            movement=original.id,
            kind=original.kind.value,
        )
    refuse_second_reversal(connection, original)
    when = on or original.occurred_on
    if original.kind is MovementKind.LOSS and on is None:
        when = _correction_day(connection, clock, original.occurred_on)
    periods.require_not_before(
        when,
        floor=original.occurred_on,
        code="movement.reversal_before_original",
        subject="reversal",
    )
    if original.kind is MovementKind.ISSUE:
        _require_no_correction(connection, original)
        _require_issue_period(connection, original, when)
        return _reverse_issue(
            connection, clock, actor=actor, original=original, reason=reason, on=when
        )
    if original.kind is MovementKind.TRANSFER:
        return reverse_transfer(
            connection, clock, actor=actor, original=original, reason=reason, on=when
        )
    return reverse_return(connection, clock, actor=actor, original=original, reason=reason, on=when)


def _issue_state(
    connection: sqlite3.Connection, original: Movement
) -> tuple[Party, list[Container]]:
    """Read the issue back, refusing it unless the containers are still out with the party."""
    if original.to_party_id is None:  # pragma: no cover - an issue always has a receiver
        raise RuleViolation("the movement has no receiving party", code="movement.not_reversible")
    party = require_party(connection, original.to_party_id)
    require_untouched_lot(connection, original)
    containers = [
        require_container(connection, container_id)
        for container_id in movement_records.container_ids_for(connection, original.id)
    ]
    for container in containers:
        require_held_by(container, party)
        if container.state is not ContainerState.ISSUED:
            raise RuleViolation(
                f"{container.serial} is {container.state.value}; "
                "the issue is no longer the last word",
                code="movement.reversal_conflict",
                movement=original.id,
                serial=container.serial,
                state=container.state.value,
            )
    return party, containers


def _take_the_stock_back(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    party: Party,
    containers: list[Container],
    reversal_id: str,
    on: date,
) -> None:
    """Return the containers themselves, or the pooled balance when there were none."""
    if not containers:
        pool_balances.adjust(
            connection,
            type_id=original.type_id,
            party_id=party.id,
            delta=-original.quantity,
        )
        pool_balances.adjust(
            connection,
            type_id=original.type_id,
            party_id=None,
            delta=original.quantity,
        )
        return
    for container in containers:
        transition(
            connection,
            clock,
            actor=actor,
            container=container,
            kind=MovementKind.RETURN,
            new_state=next_state(container.state, MovementKind.RETURN),
            holder_party_id=None,
            occurred_on=on,
        )
    movement_records.link_containers(
        connection,
        movement_id=reversal_id,
        container_ids=tuple(container.id for container in containers),
    )


def _close_the_lot(
    connection: sqlite3.Connection, *, original: Movement, reversal_id: str, on: date
) -> None:
    """Consume the lot the issue opened, which is what puts the liability back."""
    lot = connection.execute(
        "SELECT id FROM deposit_holdings WHERE issue_movement_id = ?",
        (original.id,),
    ).fetchone()
    if lot is None:  # pragma: no cover - _require_untouched_lot found it a line earlier
        raise RuleViolation(
            "the issue opened no lot, so there is nothing to close",
            code="movement.not_reversible",
            movement=original.id,
        )
    consume_from(
        connection,
        holding_id=str(lot["id"]),
        quantity=original.quantity,
        movement_id=reversal_id,
        on=on,
    )


def _reverse_issue(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    reason: str,
    on: date,
) -> Movement:
    """Undo an issue: the containers come back and the lot it opened closes."""
    party, containers = _issue_state(connection, original)
    reversal = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.RETURN,
        type_id=original.type_id,
        quantity=original.quantity,
        from_party_id=party.id,
        to_party_id=None,
        occurred_on=on,
        reference=f"reversal of {original.id}",
        note=reason,
        reverses_movement_id=original.id,
    )
    _take_the_stock_back(
        connection,
        clock,
        actor=actor,
        original=original,
        party=party,
        containers=containers,
        reversal_id=reversal.id,
        on=on,
    )
    _close_the_lot(connection, original=original, reversal_id=reversal.id, on=on)
    return reversal


def _require_no_correction(connection: sqlite3.Connection, original: Movement) -> None:
    """A cancelled issue must not leave its correction behind on the customer's account."""
    if not _corrected_by(connection, original):
        return
    latest = connection.execute(
        f"""SELECT m.id,m.occurred_on FROM movements m WHERE m.reference=?
            AND {movement_records.live_movement("m")} ORDER BY m.id DESC LIMIT 1""",
        (_correction_mark(original),),
    ).fetchone()
    raise RuleViolation(
        f"{original.id} has a live quantity correction. Reverse that first with "
        f'movements reverse {latest[0]} --on {latest[1]} --reason "issue cancelled"',
        code="movement.corrected",
        movement=original.id,
        correction=latest[0],
    )


def _require_issue_period(connection: sqlite3.Connection, original: Movement, when: date) -> None:
    try:
        periods.require_open(connection, when)
    except RuleViolation as exc:
        raise RuleViolation(
            f"{exc}. For a pooled quantity change use movements correct-quantity {original.id} "
            "with --quantity and --reason. For a cancellation use movements reverse with --on.",
            code=exc.code,
            **exc.details,
        ) from exc


def _correction_day(connection: sqlite3.Connection, clock: Clock, original: date) -> date:
    for period in periods.listing(connection, include_open=False):
        if period.period_start <= original <= period.period_end:
            return clock.now().date()
    return original


def _correction_mark(original: Movement) -> str:
    return f"{movement_records.CORRECTION_OF}{original.id}"


def _corrected_by(connection: sqlite3.Connection, original: Movement) -> int:
    """What earlier corrections already added to this issue, or took off it."""
    return int(
        connection.execute(
            f"""SELECT COALESCE(SUM(CASE WHEN m.kind = 'issue' THEN m.quantity
                                        ELSE -m.quantity END), 0)
                FROM movements AS m
                WHERE m.reference = ? AND {movement_records.live_movement("m")}""",
            (_correction_mark(original),),
        ).fetchone()[0]
    )


def _undo_reductions(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    difference: int,
    reason: str,
    on: date,
) -> tuple[int, Movement | None]:
    """Give back what earlier corrections took, to the same lots at the same prices.

    Returns what is left to book, which is below zero when a correction was larger.
    """
    undone = None
    rows = connection.execute(
        f"""SELECT m.id,m.quantity FROM movements m WHERE m.reference=? AND m.kind='return'
            AND {movement_records.live_movement("m")} ORDER BY m.id DESC""",
        (_correction_mark(original),),
    ).fetchall()
    for movement_id, quantity in rows:
        if difference <= 0:
            break
        undone = _reverse(
            connection, clock, actor=actor, movement_id=movement_id, reason=reason, on=on
        )
        difference -= int(quantity)
    return difference, undone


def _correct_by_difference(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    party: Party,
    lot: sqlite3.Row,
    difference: int,
    over_promise: str | None,
    reason: str,
    on: date,
) -> Movement:
    """Book only the difference once part of the issue has moved on.

    Apply decreases to earlier additions first, then the original and remaining FIFO lots.
    """
    if not reason.strip():
        raise RuleViolation("a correction needs a reason", code="movement.missing_reason")
    periods.require_not_before(
        on,
        floor=original.occurred_on,
        code="movement.reversal_before_original",
        subject="correction",
    )
    difference, undone = _undo_reductions(
        connection,
        clock,
        actor=actor,
        original=original,
        difference=difference,
        reason=reason,
        on=on,
    )
    if undone and not difference:
        return undone
    lots = connection.execute(
        """SELECT h.id,h.quantity_outstanding FROM deposit_holdings h
           JOIN movements m ON m.id=h.issue_movement_id
           WHERE h.party_id=? AND h.type_id=? AND h.quantity_outstanding>0 AND h.acquired_on<=?
           ORDER BY CASE WHEN m.reference=? THEN 0 WHEN h.id=? THEN 1 ELSE 2 END,
                    h.issued_on,h.id""",
        (party.id, original.type_id, on.isoformat(), _correction_mark(original), lot["id"]),
    ).fetchall()
    left = sum(int(item[1]) for item in lots)
    if left + difference < 0:
        returned = connection.execute(
            f"""SELECT m.id FROM movements m WHERE m.from_party_id=? AND m.type_id=?
               AND m.kind='return' AND {movement_records.live_movement("m")}
               ORDER BY EXISTS(SELECT 1 FROM holding_consumptions c
                   WHERE c.movement_id=m.id AND c.holding_id=?) DESC,
                   m.occurred_on DESC,m.id DESC LIMIT 1""",
            (party.id, original.type_id, lot["id"]),
        ).fetchone()
        hint = (
            f" Reverse the excess return with movements reverse {returned[0]} "
            f'--on {clock.now().date()} --reason "return counted too high"'
            if returned
            else " Check movements list for transfers or losses."
        )
        raise RuleViolation(
            f"only {left} still out for {party.code}, {-difference} needed." + hint,
            code="movement.correction_exceeds_outstanding",
            movement=original.id,
            outstanding=left,
        )
    added = difference > 0
    rate = int(lot["rate_cents"])
    if added:
        require_within_limit(
            connection, party_id=party.id, additional_cents=difference * rate, on=on
        )
    correction = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.ISSUE if added else MovementKind.RETURN,
        type_id=original.type_id,
        quantity=abs(difference),
        from_party_id=None if added else party.id,
        to_party_id=party.id if added else None,
        occurred_on=on,
        reference=_correction_mark(original),
        over_promise=over_promise if added else None,
        note=reason,
    )
    pool_balances.transfer_between(
        connection,
        type_id=original.type_id,
        from_party_id=None if added else party.id,
        to_party_id=party.id if added else None,
        quantity=abs(difference),
    )
    if added:
        open_holding(
            connection,
            party_id=party.id,
            type_id=original.type_id,
            issue_movement_id=correction.id,
            rate_cents=rate,
            quantity=difference,
            issued_on=date.fromisoformat(str(lot["issued_on"])),
            acquired_on=on,
        )
    else:
        needed = -difference
        for holding_id, available in lots:
            take = min(needed, available)
            consume_from(
                connection, holding_id=holding_id, quantity=take, movement_id=correction.id, on=on
            )
            needed -= take
            if not needed:
                break
    return correction


def correct_quantity(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    movement_id: str,
    quantity: int,
    reason: str,
    on: date | None = None,
    over_promise: str | None = None,
) -> Movement:
    """Put a pooled issue right, preserving both the contracted price and the age."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    original = movement_records.by_id(connection, movement_id)
    if original.kind is not MovementKind.ISSUE or original.to_party_id is None:
        raise RuleViolation(
            "only a pooled issue has a correctable quantity", code="movement.not_correctable"
        )
    target = resolve(
        connection,
        type_reference=original.type_id,
        party_reference=original.to_party_id,
        serials=(),
        quantity=quantity,
    )
    party = party_of(target)
    refuse_second_reversal(connection, original)
    corrected = _corrected_by(connection, original)
    difference = quantity - original.quantity - corrected
    if not difference:
        raise RuleViolation("that quantity is already recorded", code="movement.same_quantity")
    lot = connection.execute(
        """SELECT id, rate_cents, issued_on, quantity_issued, quantity_outstanding
           FROM deposit_holdings WHERE issue_movement_id = ?""",
        (original.id,),
    ).fetchone()
    if lot is None:
        raise RuleViolation("the issue has no lot", code="movement.reversal_conflict")
    if corrected or int(lot["quantity_outstanding"]) != int(lot["quantity_issued"]):
        correction = _correct_by_difference(
            connection,
            clock,
            actor=actor,
            original=original,
            party=party,
            lot=lot,
            difference=difference,
            over_promise=over_promise,
            reason=reason,
            on=on or clock.now().date(),
        )
        reservation_closing.follow_correction(
            connection,
            clock,
            actor=actor,
            old_movement=original.id,
            new_movement=original.id,
            was=original.quantity + corrected,
            quantity=quantity,
            reason=reason,
        )
        return correction
    on = on or _correction_day(connection, clock, original.occurred_on)
    _reverse(connection, clock, actor=actor, movement_id=original.id, reason=reason, on=on)
    rate = int(lot["rate_cents"])
    # Less stock and less deposit than before ask nobody's leave again.
    takes_less = difference < 0
    if not takes_less:
        require_within_limit(connection, party_id=party.id, additional_cents=quantity * rate, on=on)
    replacement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.ISSUE,
        type_id=original.type_id,
        quantity=quantity,
        from_party_id=None,
        to_party_id=party.id,
        occurred_on=on,
        reference=original.reference,
        over_promise=over_promise,
        note=reason,
        takes_less=takes_less,
    )
    send_out(
        connection, clock, actor=actor, target=target, occurred_on=on, movement_id=replacement.id
    )
    open_holding(
        connection,
        party_id=party.id,
        type_id=original.type_id,
        issue_movement_id=replacement.id,
        rate_cents=rate,
        quantity=quantity,
        issued_on=date.fromisoformat(str(lot["issued_on"])),
        acquired_on=on,
    )
    reservation_closing.follow_correction(
        connection,
        clock,
        actor=actor,
        old_movement=original.id,
        new_movement=replacement.id,
        was=original.quantity,
        quantity=quantity,
        reason=reason,
    )
    return replacement
