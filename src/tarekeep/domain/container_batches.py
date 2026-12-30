"""A delivery of containers, registered as one run instead of fifty.

A new batch of kegs arrives with numbers stamped on them: KEG-1001 to KEG-1050. Registering
them one command at a time is fifty chances to mistype a number, and the pool then carries a
serial nobody owns. This builds the whole run, refuses it whole if any number is already in
the pool, and writes nothing on a refusal.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import audit
from tarekeep.domain.container_types import require_active_type, require_type
from tarekeep.domain.containers import register
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import InputError, RuleViolation
from tarekeep.spec.enums import Capability, Tracking
from tarekeep.spec.models import Actor, Container

MAX_BATCH = 500


@dataclass(frozen=True)
class BatchPlan:
    """The serials a batch would write, before anything is written."""

    serials: tuple[str, ...]
    already_there: tuple[str, ...]
    type_code: str

    def payload(self) -> dict[str, object]:
        """The plan as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "count": len(self.serials),
            "first": self.serials[0] if self.serials else None,
            "last": self.serials[-1] if self.serials else None,
            "already_there": list(self.already_there),
        }


def plan_batch(
    connection: sqlite3.Connection,
    *,
    type_reference: str,
    prefix: str,
    start: int,
    count: int,
    width: int | None = None,
) -> BatchPlan:
    """Work out the serials a batch would write and which of them are taken."""
    if count < 1:
        raise InputError("count must be at least 1", code="input.count_too_small")
    if count > MAX_BATCH:
        raise InputError(
            f"a batch is at most {MAX_BATCH} containers",
            code="container.batch_too_large",
            count=count,
        )
    if start < 0:
        raise InputError("start cannot be negative", code="input.start_negative")
    container_type = require_active_type(connection, type_reference)
    if container_type.tracking is not Tracking.SERIAL:
        raise RuleViolation(
            f"type {container_type.code} is counted in pools, not by serial",
            code="container.pooled_type",
            type=container_type.code,
        )
    digits = len(str(start)) if width is None else width
    serials = tuple(f"{prefix}{str(start + step).zfill(digits)}" for step in range(count))
    taken = [
        serial
        for serial in serials
        if connection.execute("SELECT 1 FROM containers WHERE serial = ?", (serial,)).fetchone()
        is not None
    ]
    return BatchPlan(serials=serials, already_there=tuple(taken), type_code=container_type.code)


def register_batch(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_reference: str,
    prefix: str,
    start: int,
    count: int,
    acquired_on: date,
    note: str | None = None,
    width: int | None = None,
) -> tuple[Container, ...]:
    """Write a whole delivery of serial-tracked containers, or none of it."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    plan = plan_batch(
        connection,
        type_reference=type_reference,
        prefix=prefix,
        start=start,
        count=count,
        width=width,
    )
    if plan.already_there:
        raise RuleViolation(
            f"{len(plan.already_there)} of the serials are already in the pool, "
            f"starting with {plan.already_there[0]}",
            code="container.serial_taken",
            serial=plan.already_there[0],
            taken=len(plan.already_there),
        )
    written = tuple(
        register(
            connection,
            clock,
            actor=actor,
            serial=serial,
            type_reference=type_reference,
            acquired_on=acquired_on,
            note=note,
        )
        for serial in plan.serials
    )
    container_type = require_type(connection, type_reference)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="container.batch",
        entity_type="container_type",
        entity_id=container_type.id,
        after={"count": len(written), "first": plan.serials[0], "last": plan.serials[-1]},
    )
    return tuple(written)
