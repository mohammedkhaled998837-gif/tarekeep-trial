"""Withdraw only a scheduled, unused price. Keep its terms and reason in the audit trail."""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import audit, periods
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import ConflictError, NotFoundError, RuleViolation
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor, ContainerType, Party


def check_schedule(
    *, today: date, start: date, latest: date, type_code: str, party_code: str | None = None
) -> None:
    if start > latest:
        return
    command = f"parties withdraw-rate {party_code}" if party_code else "types withdraw-rate"
    hint = (
        f'use {command} {type_code} --from {latest} --reason "wrong price"'
        if latest > today
        else f"set the next price on a later day. {command} only withdraws future prices"
    )
    message = f"rate history is append-only. The latest rate starts {latest}. To correct it, {hint}"
    if start == latest:
        raise ConflictError(
            message, code="rate.duplicate_date", type=type_code, effective_from=start.isoformat()
        )
    raise RuleViolation(
        message,
        code="rate.not_append_only",
        type=type_code,
        latest_effective_from=latest.isoformat(),
        party=party_code,
    )


def withdraw(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    container_type: ContainerType,
    start: date,
    reason: str,
    party: Party | None = None,
) -> str:
    require_capability(actor, Capability.SET_DEPOSIT_RATE)
    if not reason.strip():
        raise RuleViolation("give a withdrawal reason with --reason", code="rate.reason_required")
    if start <= clock.now().date():
        raise RuleViolation(
            "only a future price can be withdrawn. Set a new price on a later day",
            code="rate.in_force",
        )
    periods.require_open(connection, start)
    type_id = container_type.id
    day = start.isoformat()
    if party is None:
        row = connection.execute(
            "SELECT * FROM deposit_rates WHERE container_type_id=? AND effective_from=?",
            (type_id, day),
        ).fetchone()
    else:
        row = connection.execute(
            "SELECT * FROM party_rates WHERE party_id=? "
            "AND container_type_id=? AND effective_from=?",
            (party.id, type_id, day),
        ).fetchone()
    if not row:
        raise NotFoundError(
            f"no price starts on {day} for {container_type.code}", code="rate.missing"
        )
    used = connection.execute(
        """SELECT id FROM deposit_holdings WHERE type_id=? AND rate_cents=? AND issued_on>=?
           AND (? IS NULL OR party_id=?) LIMIT 1""",
        (type_id, row["deposit_cents"], day, party and party.id, party and party.id),
    ).fetchone()
    if used:
        raise RuleViolation(
            f"lot {used[0]} already carries this price. Set a later price", code="rate.in_use"
        )
    if party is None:
        if not connection.execute(
            "SELECT 1 FROM deposit_rates WHERE container_type_id=? AND id<>?", (type_id, row["id"])
        ).fetchone():
            raise RuleViolation(
                "a type must keep a price. Schedule a replacement on a later day first",
                code="rate.only_price",
            )
        connection.execute("DELETE FROM deposit_rates WHERE id=?", (row["id"],))
    else:
        connection.execute("DELETE FROM party_rates WHERE id=?", (row["id"],))
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.withdraw_rate" if party else "type.withdraw_rate",
        entity_type="party" if party else "container_type",
        entity_id=party.id if party else type_id,
        before=dict(row),
        after={"reason": reason.strip(), "withdrawn_id": row["id"]},
    )
    return str(row["id"])
