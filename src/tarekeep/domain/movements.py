"""Issue, return and transfer: the movements that carry deposit money.

An issue opens a holding at the rate in force that day, a return consumes the
party's oldest holdings first and so refunds each container at the rate it was
actually charged, and a transfer moves custody without moving money: the
receiver inherits the sender's lots at their original rates and dates.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import movement_custody as custody
from tarekeep.domain import (
    movement_records,
    party_rates,
    pool_balances,
    reservation_closing,
)
from tarekeep.domain.container_types import require_active_type
from tarekeep.domain.containers import transition
from tarekeep.domain.holdings import (
    consume,
    limit_breach,
    open_holding,
    require_within_limit,
)
from tarekeep.domain.movement_targets import (
    Target,
    party_of,
    require_held_by,
    resolve,
)
from tarekeep.domain.parties import require_active_party
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.transitions import next_state
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import Capability, MovementKind, PartyRole, Tracking
from tarekeep.spec.models import Actor, Movement, Party


def intake(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_reference: str,
    occurred_on: date,
    quantity: int,
    reference: str | None = None,
    note: str | None = None,
) -> Movement:
    """Take new pooled stock onto the operator's site.

    Serial-tracked containers arrive through registration instead, so this
    refuses them rather than inventing a second way to add one.
    """
    require_capability(actor, Capability.RECORD_MOVEMENT)
    container_type = require_active_type(connection, type_reference)
    if container_type.tracking is not Tracking.SERIAL:
        movement = movement_records.insert(
            connection,
            clock,
            actor=actor,
            kind=MovementKind.INTAKE,
            type_id=container_type.id,
            quantity=quantity,
            from_party_id=None,
            to_party_id=None,
            occurred_on=occurred_on,
            reference=reference,
            note=note,
        )
        pool_balances.adjust(
            connection,
            type_id=container_type.id,
            party_id=None,
            delta=quantity,
        )
        return movement
    raise RuleViolation(
        f"type {container_type.code} is tracked by serial, so new stock is registered",
        code="movement.serial_unsupported",
        type=container_type.code,
    )


def issue(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_reference: str,
    party_reference: str,
    occurred_on: date,
    serials: tuple[str, ...] = (),
    quantity: int | None = None,
    reference: str | None = None,
    allow_duplicate: bool = False,
    note: str | None = None,
    over_promise: str | None = None,
    reservation_reference: str | None = None,
    over_cap: str | None = None,
) -> Movement:
    """Send containers out to a party and open the deposit they carry.

    When the issue is the pickup a reservation was made for, the promise is
    closed in the same transaction: the containers left, so the capacity it held
    is spent rather than promised twice.
    """
    require_capability(actor, Capability.RECORD_MOVEMENT)
    target = resolve(
        connection,
        type_reference=type_reference,
        party_reference=party_reference,
        serials=serials,
        quantity=quantity,
    )
    party = party_of(target)
    if not allow_duplicate:
        movement_records.check_docket(
            connection,
            kind=MovementKind.ISSUE,
            party_id=party.id,
            type_id=target.container_type.id,
            quantity=target.quantity,
            reference=reference,
            on=occurred_on,
        )
    if party.role is not PartyRole.CUSTOMER:
        raise RuleViolation(
            f"{party.code} is a {party.role.value}, so stock cannot be issued to it",
            code="issue.not_a_customer",
            party=party.code,
            role=party.role.value,
        )
    rate_cents = party_rates.charge_cents(
        connection, party_id=party.id, type_id=target.container_type.id, on=occurred_on
    )
    breach = limit_breach(
        connection,
        party_id=party.id,
        additional_cents=target.quantity * rate_cents,
        on=occurred_on,
    )
    if breach is not None and over_cap is None:
        require_within_limit(
            connection,
            party_id=party.id,
            additional_cents=target.quantity * rate_cents,
            on=occurred_on,
        )
    if breach is not None and over_cap is not None:
        # Going over the cap is a decision, not an accident: it needs the capability that
        # can change a customer's terms, and it is written on the movement with the reason.
        require_capability(actor, Capability.MANAGE_MASTER_DATA)
    movement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.ISSUE,
        type_id=target.container_type.id,
        quantity=target.quantity,
        from_party_id=None,
        to_party_id=party.id,
        occurred_on=occurred_on,
        reference=reference,
        note=note,
        over_promise=over_promise,
        over_cap_note=over_cap,
        over_cap_by=actor.id if over_cap is not None else None,
    )
    custody.send_out(
        connection,
        clock,
        actor=actor,
        target=target,
        occurred_on=occurred_on,
        movement_id=movement.id,
    )
    open_holding(
        connection,
        party_id=party.id,
        type_id=target.container_type.id,
        issue_movement_id=movement.id,
        rate_cents=rate_cents,
        quantity=target.quantity,
        issued_on=occurred_on,
    )
    if reservation_reference is not None:
        reservation_closing.fulfil_for_issue(
            connection,
            clock,
            actor=actor,
            reference=reservation_reference,
            note=note,
            party_id=party.id,
            type_id=target.container_type.id,
            quantity=target.quantity,
            movement_id=movement.id,
        )
    return movement


def give_back(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_reference: str,
    party_reference: str,
    occurred_on: date,
    serials: tuple[str, ...] = (),
    quantity: int | None = None,
    reference: str | None = None,
    allow_duplicate: bool = False,
    note: str | None = None,
) -> Movement:
    """Take containers back from a party and release the deposit they carried."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    target = resolve(
        connection,
        type_reference=type_reference,
        party_reference=party_reference,
        serials=serials,
        quantity=quantity,
    )
    party = party_of(target)
    if not allow_duplicate:
        movement_records.check_docket(
            connection,
            kind=MovementKind.RETURN,
            party_id=party.id,
            type_id=target.container_type.id,
            quantity=target.quantity,
            reference=reference,
            on=occurred_on,
        )
    custody.require_held_by_then(connection, target=target, occurred_on=occurred_on)
    movement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.RETURN,
        type_id=target.container_type.id,
        quantity=target.quantity,
        from_party_id=party.id,
        to_party_id=None,
        occurred_on=occurred_on,
        reference=reference,
        note=note,
    )
    custody.take_in(
        connection,
        clock,
        actor=actor,
        target=target,
        occurred_on=occurred_on,
        movement_id=movement.id,
    )
    consume(
        connection,
        party_id=party.id,
        type_id=target.container_type.id,
        quantity=target.quantity,
        movement_id=movement.id,
        on=occurred_on,
    )
    return movement


def _move_the_custody(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    target: Target,
    sender: Party,
    receiver: Party,
    movement_id: str,
    occurred_on: date,
) -> None:
    """Hand the containers over, or move the pooled balance, and reassign the lots."""
    if target.serialised:
        for container in target.containers:
            require_held_by(container, sender)
            transition(
                connection,
                clock,
                actor=actor,
                container=container,
                kind=MovementKind.TRANSFER,
                new_state=next_state(
                    container.state,
                    MovementKind.TRANSFER,
                    destination_role=receiver.role,
                ),
                holder_party_id=receiver.id,
                occurred_on=occurred_on,
            )
        movement_records.link_containers(
            connection,
            movement_id=movement_id,
            container_ids=tuple(container.id for container in target.containers),
        )
    else:
        pool_balances.transfer_between(
            connection,
            type_id=target.container_type.id,
            from_party_id=sender.id,
            to_party_id=receiver.id,
            quantity=target.quantity,
        )
    custody.reassign_holdings(
        connection,
        target=target,
        sender_id=sender.id,
        receiver_id=receiver.id,
        movement_id=movement_id,
        occurred_on=occurred_on,
    )


def hand_over(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_reference: str,
    from_reference: str,
    to_reference: str,
    occurred_on: date,
    serials: tuple[str, ...] = (),
    quantity: int | None = None,
    reference: str | None = None,
    note: str | None = None,
    over_cap: str | None = None,
) -> Movement:
    """Move custody from one party to another, carrying the deposit with it."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    target = resolve(
        connection,
        type_reference=type_reference,
        party_reference=from_reference,
        serials=serials,
        quantity=quantity,
    )
    sender = party_of(target)
    custody.require_held_by_then(connection, target=target, occurred_on=occurred_on)
    receiver = require_active_party(connection, to_reference)
    if receiver.id == sender.id:
        raise RuleViolation(
            "a transfer needs two different parties",
            code="movement.same_location",
            party=sender.code,
        )
    if receiver.role is PartyRole.DEPOT:
        raise RuleViolation(
            f"{receiver.code} is a depot, which answers for no deposit. "
            "Record the stock as a return from the party that held it.",
            code="movement.to_depot",
            party=receiver.code,
        )
    # The deposit goes with the containers, so the receiver takes on liability it did
    # not have before: a cap that would have refused the issue is not there to refuse
    # the hand-over, and the check has to happen here or a party can be walked past its
    # cap one transfer at a time. The rate is the one the day charges the receiver, the
    # same guard an issue uses; the lots themselves keep the rates they were opened at.
    # It can be set aside with a reason, exactly as an issue can.
    carried_cents = target.quantity * party_rates.charge_cents(
        connection, party_id=receiver.id, type_id=target.container_type.id, on=occurred_on
    )
    breach = limit_breach(
        connection, party_id=receiver.id, additional_cents=carried_cents, on=occurred_on
    )
    if breach is not None and over_cap is None:
        require_within_limit(
            connection, party_id=receiver.id, additional_cents=carried_cents, on=occurred_on
        )
    if breach is not None and over_cap is not None:
        require_capability(actor, Capability.MANAGE_MASTER_DATA)
    movement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.TRANSFER,
        type_id=target.container_type.id,
        quantity=target.quantity,
        from_party_id=sender.id,
        to_party_id=receiver.id,
        occurred_on=occurred_on,
        reference=reference,
        note=note,
        over_cap_note=over_cap,
        over_cap_by=actor.id if over_cap is not None else None,
    )
    _move_the_custody(
        connection,
        clock,
        actor=actor,
        target=target,
        sender=sender,
        receiver=receiver,
        movement_id=movement.id,
        occurred_on=occurred_on,
    )
    return movement


__all__ = [
    "CapOverride",
    "Reversal",
    "cap_overrides",
    "give_back",
    "hand_over",
    "intake",
    "issue",
    "reversals",
]

from tarekeep.domain.movement_overrides import (  # noqa: E402  (re-exported for callers)
    CapOverride,
    Reversal,
    cap_overrides,
    reversals,
)
