"""Resolving what a movement is about, and the guards every movement shares.

Callers name a type and a party by code and containers by serial. This module
turns those into records once, refuses a movement that mixes the two counting
models, and holds the "is this party actually holding it" guard so every entry
point asks the same question in the same way.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tarekeep.domain.container_types import require_active_type
from tarekeep.domain.containers import require_container
from tarekeep.domain.parties import require_active_party
from tarekeep.errors import InputError, RuleViolation
from tarekeep.spec.enums import Tracking
from tarekeep.spec.models import Container, ContainerType, Party


@dataclass(frozen=True)
class Target:
    """What one movement is about, after the references were resolved."""

    container_type: ContainerType
    party: Party | None
    containers: tuple[Container, ...]
    quantity: int

    @property
    def serialised(self) -> bool:
        """Whether this type is counted per container rather than per pool."""
        return self.container_type.tracking is Tracking.SERIAL


def resolve(
    connection: sqlite3.Connection,
    *,
    type_reference: str,
    party_reference: str | None,
    serials: tuple[str, ...],
    quantity: int | None,
    require_serialised: bool = False,
) -> Target:
    """Resolve references into a target, refusing a mismatched counting model."""
    container_type = require_active_type(connection, type_reference)
    party = None if party_reference is None else require_active_party(connection, party_reference)
    if container_type.tracking is not Tracking.SERIAL:
        return _resolve_pooled(container_type, party, serials, quantity, require_serialised)
    return _resolve_serialised(connection, container_type, party, serials, quantity)


def party_of(target: Target) -> Party:
    """The party a movement needs; a caller that forgot one is a bug, not input."""
    if target.party is None:  # pragma: no cover - every caller that needs one passes it
        raise InputError("this movement needs a party", code="input.missing_party")
    return target.party


def require_held_by(container: Container, party: Party) -> None:
    """Refuse a movement on a container the named party does not hold."""
    if container.holder_party_id != party.id:
        raise RuleViolation(
            f"{container.serial} is not held by {party.code}",
            code="container.not_held",
            serial=container.serial,
            party=party.code,
            state=container.state.value,
        )


def _resolve_pooled(
    container_type: ContainerType,
    party: Party | None,
    serials: tuple[str, ...],
    quantity: int | None,
    require_serialised: bool,
) -> Target:
    if require_serialised:
        raise RuleViolation(
            f"type {container_type.code} is counted in pools, not by serial",
            code="movement.pooled_unsupported",
            type=container_type.code,
        )
    if serials:
        raise InputError(
            f"type {container_type.code} is counted in pools, so it takes --quantity",
            code="input.serials_on_pooled_type",
            type=container_type.code,
        )
    if quantity is None or quantity <= 0:
        raise InputError(
            f"type {container_type.code} needs a positive --quantity",
            code="input.missing_quantity",
            type=container_type.code,
        )
    return Target(container_type=container_type, party=party, containers=(), quantity=quantity)


def _resolve_serialised(
    connection: sqlite3.Connection,
    container_type: ContainerType,
    party: Party | None,
    serials: tuple[str, ...],
    quantity: int | None,
) -> Target:
    if quantity is not None:
        raise InputError(
            f"type {container_type.code} is counted by serial, so it takes --serial",
            code="input.quantity_on_serial_type",
            type=container_type.code,
        )
    if not serials:
        raise InputError(
            "a serial-tracked movement needs at least one --serial",
            code="input.missing_serials",
        )
    cleaned = [serial.strip() for serial in serials]
    if len({serial.upper() for serial in cleaned}) != len(cleaned):
        raise InputError(
            "the same serial is listed twice",
            code="input.duplicate_serial",
            serials=cleaned,
        )
    containers: list[Container] = []
    for serial in cleaned:
        container = require_container(connection, serial)
        if container.type_id != container_type.id:
            raise RuleViolation(
                f"{container.serial} is not a {container_type.code}",
                code="container.wrong_type",
                serial=container.serial,
                type=container_type.code,
            )
        containers.append(container)
    return Target(
        container_type=container_type,
        party=party,
        containers=tuple(containers),
        quantity=len(containers),
    )
