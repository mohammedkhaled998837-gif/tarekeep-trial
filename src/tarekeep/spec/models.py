"""Declarations: the records the domain reasons about.

These are the shapes that cross layer boundaries. Each one knows how to render
itself as the JSON object the CLI emits, so the wire shape has one home.

The statement shapes - the period, its correction, the settlement against it and the
dispute about it - are in :mod:`tarekeep.spec.statement_models` and are re-exported
here, so the rest of the package keeps importing them from one place.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from tarekeep.clock import to_iso_date, to_timestamp
from tarekeep.money import format_cents
from tarekeep.spec.enums import (
    ActorRole,
    ContainerState,
    MovementKind,
    PartyRole,
    ReservationStatus,
    Tracking,
)
from tarekeep.spec.statement_models import (
    Settlement,
    Statement,
    StatementDispute,
    StatementLine,
)


@dataclass(frozen=True)
class Actor:
    """A person or process that signs its changes."""

    id: str
    name: str
    role: ActorRole
    active: bool

    def payload(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "role": self.role.value, "active": self.active}


@dataclass(frozen=True)
class Party:
    """A customer, carrier or depot the pool interacts with."""

    id: str
    code: str
    name: str
    role: PartyRole
    active: bool
    deposit_limit_cents: int | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "role": self.role.value,
            "active": self.active,
            "phone": self.phone,
            "email": self.email,
            "address": self.address,
            "deposit_limit": None
            if self.deposit_limit_cents is None
            else format_cents(self.deposit_limit_cents),
            "deposit_limit_cents": self.deposit_limit_cents,
        }


@dataclass(frozen=True)
class ContainerType:
    """A kind of container the operator owns and lends."""

    id: str
    code: str
    name: str
    tracking: Tracking
    active: bool
    note: str | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "tracking": self.tracking.value,
            "active": self.active,
            "note": self.note,
        }


@dataclass(frozen=True)
class DepositRate:
    """A deposit price for one container type, in force from a date."""

    id: str
    container_type_id: str
    deposit_cents: int
    effective_from: date
    recorded_at: datetime
    note: str | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "container_type_id": self.container_type_id,
            "deposit": format_cents(self.deposit_cents),
            "deposit_cents": self.deposit_cents,
            "effective_from": to_iso_date(self.effective_from),
            "recorded_at": to_timestamp(self.recorded_at),
            "note": self.note,
        }


@dataclass(frozen=True)
class PartyRate:
    """A deposit price agreed with one party for one container type."""

    id: str
    party_id: str
    container_type_id: str
    deposit_cents: int
    effective_from: date
    recorded_at: datetime
    note: str | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "party_id": self.party_id,
            "container_type_id": self.container_type_id,
            "deposit": format_cents(self.deposit_cents),
            "deposit_cents": self.deposit_cents,
            "effective_from": to_iso_date(self.effective_from),
            "recorded_at": to_timestamp(self.recorded_at),
            "note": self.note,
        }


@dataclass(frozen=True)
class Container:
    """One physical container, tracked by serial number."""

    id: str
    serial: str
    type_id: str
    state: ContainerState
    holder_party_id: str | None
    acquired_on: date
    retired_on: date | None
    note: str | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "serial": self.serial,
            "note": self.note,
            "type_id": self.type_id,
            "state": self.state.value,
            "holder_party_id": self.holder_party_id,
            "acquired_on": to_iso_date(self.acquired_on),
            "retired_on": None if self.retired_on is None else to_iso_date(self.retired_on),
        }


@dataclass(frozen=True)
class Movement:
    """One recorded change to the pool, signed by an actor."""

    id: str
    kind: MovementKind
    type_id: str
    quantity: int
    from_party_id: str | None
    to_party_id: str | None
    occurred_on: date
    reference: str | None
    note: str | None
    actor_id: str
    recorded_at: datetime
    container_ids: tuple[str, ...] = ()

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind.value,
            "type_id": self.type_id,
            "quantity": self.quantity,
            "container_ids": list(self.container_ids),
            "from_party_id": self.from_party_id,
            "to_party_id": self.to_party_id,
            "occurred_on": to_iso_date(self.occurred_on),
            "reference": self.reference,
            "note": self.note,
            "actor_id": self.actor_id,
            "recorded_at": to_timestamp(self.recorded_at),
        }


@dataclass(frozen=True)
class AuditEvent:
    """One signed change, as it will be read back."""

    position: int
    at: datetime
    actor_id: str
    action: str
    entity_type: str
    entity_id: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None

    def payload(self) -> dict[str, Any]:
        return {
            "position": self.position,
            "at": to_timestamp(self.at),
            "actor_id": self.actor_id,
            "action": self.action,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "before": self.before,
            "after": self.after,
        }


@dataclass(frozen=True)
class Reservation:
    """A promise of pooled stock to one party for a pickup day.

    A reservation holds no stock and moves nothing: it is the operator's word
    that the quantity will be on site on the day. It stops being a promise when
    it is fulfilled, cancelled or allowed to lapse.
    """

    id: str
    party_id: str
    type_id: str
    quantity: int
    pickup_on: date
    expires_on: date
    status: ReservationStatus
    note: str | None = None
    closed_at: datetime | None = None
    close_note: str | None = None
    movement_id: str | None = None
    by_hand: bool = False

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "party_id": self.party_id,
            "type_id": self.type_id,
            "quantity": self.quantity,
            "pickup_on": to_iso_date(self.pickup_on),
            "expires_on": to_iso_date(self.expires_on),
            "status": self.status.value,
            "note": self.note,
            "closed_at": None if self.closed_at is None else to_timestamp(self.closed_at),
            "close_note": self.close_note,
            "movement_id": self.movement_id,
            "by_hand": self.by_hand,
        }


__all__ = [
    "Actor",
    "AuditEvent",
    "Container",
    "ContainerType",
    "DepositRate",
    "Movement",
    "Party",
    "PartyRate",
    "Reservation",
    "Settlement",
    "Statement",
    "StatementDispute",
    "StatementLine",
]
